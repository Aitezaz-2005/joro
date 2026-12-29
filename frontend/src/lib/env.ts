/// <reference types="vite/client" />
import { z } from "zod";

const ENV_KEYS = [
  "VITE_API_BASE_URL",
  "VITE_SUPABASE_URL",
  "VITE_SUPABASE_ANON_KEY",
  "VITE_USE_DEMO_DATA",
] as const;

const schema = z
  .object({
    VITE_API_BASE_URL: z.string().url(),
    VITE_SUPABASE_URL: z.string().url(),
    VITE_SUPABASE_ANON_KEY: z.string().min(1),
    VITE_USE_DEMO_DATA: z.enum(["true", "false"]).optional(),
  })
  .strict();

export type Env = z.infer<typeof schema>;

/** Thrown when frontend environment variables are missing or malformed. Never carries values. */
export class EnvError extends Error {
  readonly variables: string[];

  constructor(variables: string[]) {
    super(`Invalid or missing environment variables: ${variables.join(", ")}`);
    this.name = "EnvError";
    this.variables = variables;
  }
}

/**
 * Validates the three VITE_ variables. Other keys in `raw` are ignored.
 * The error message names the invalid variables and never includes their values.
 */
export function parseEnv(raw: Record<string, unknown>): Env {
  const picked: Record<string, unknown> = {};
  for (const key of ENV_KEYS) {
    picked[key] = raw[key];
  }
  const result = schema.safeParse(picked);
  if (result.success) {
    return result.data;
  }
  const names = new Set<string>();
  for (const issue of result.error.issues) {
    const name = issue.path[0];
    if (typeof name === "string") {
      names.add(name);
    }
  }
  const variables = ENV_KEYS.filter((key) => names.has(key));
  throw new EnvError(variables.length > 0 ? [...variables] : [...ENV_KEYS]);
}

// import.meta.env is undefined when vite.config.ts (Node) imports this module for parseEnv.
// The build and dev-server check runs in the Vite plugin instead (see vite.config.ts).
export const env: Env =
  import.meta.env === undefined ? (undefined as never) : parseEnv(import.meta.env);
