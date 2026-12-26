import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { EnvError, parseEnv } from "./env";

const KEYS = ["VITE_API_BASE_URL", "VITE_SUPABASE_URL", "VITE_SUPABASE_ANON_KEY"] as const;
type Key = (typeof KEYS)[number];

const hex = fc.stringMatching(/^[0-9a-f]{12,24}$/);

const validValue = (key: Key): fc.Arbitrary<string> =>
  key === "VITE_SUPABASE_ANON_KEY"
    ? hex.map((h) => `anon-${h}`)
    : hex.map((h) => `https://${h}.example.com`);

// Malformed values: absent, empty, or (for URL variables) not parseable as a URL.
const invalidValue = (key: Key): fc.Arbitrary<string | undefined> =>
  key === "VITE_SUPABASE_ANON_KEY"
    ? fc.constantFrom<string | undefined>(undefined, "")
    : fc.oneof(
        fc.constantFrom<string | undefined>(undefined, ""),
        hex.map((h) => `not a url ${h}`),
      );

const mappingArb = fc
  .tuple(fc.boolean(), fc.boolean(), fc.boolean())
  .chain((flags) =>
    fc.tuple(
      ...KEYS.map((key, i) =>
        flags[i]
          ? invalidValue(key).map((v) => ({ key, bad: true, value: v }))
          : validValue(key).map((v) => ({ key, bad: false, value: v as string | undefined })),
      ),
    ),
  );

function toRaw(entries: { key: Key; value: string | undefined }[]): Record<string, unknown> {
  const raw: Record<string, unknown> = {};
  for (const { key, value } of entries) {
    if (value !== undefined) raw[key] = value;
  }
  return raw;
}

describe("Property 12: Frontend environment validation names invalid variables", () => {
  /**
   * **Validates: Requirements 3.8**
   */
  it("throws naming exactly the invalid subset and never leaks supplied values", () => {
    fc.assert(
      fc.property(mappingArb, (entries) => {
        const raw = toRaw(entries);
        const badKeys = entries.filter((e) => e.bad).map((e) => e.key);

        if (badKeys.length === 0) {
          expect(parseEnv(raw)).toEqual(raw);
          return;
        }

        let thrown: unknown;
        try {
          parseEnv(raw);
        } catch (error) {
          thrown = error;
        }
        expect(thrown).toBeInstanceOf(EnvError);
        const err = thrown as EnvError;
        expect([...err.variables].sort()).toEqual([...badKeys].sort());
        for (const key of KEYS) {
          expect(err.message.includes(key)).toBe(badKeys.includes(key));
        }
        for (const { value } of entries) {
          if (value) expect(err.message).not.toContain(value);
        }
      }),
      { numRuns: 100 },
    );
  });

  it("ignores unrelated keys for a fully valid mapping", () => {
    const valid = {
      VITE_API_BASE_URL: "https://api.example.com",
      VITE_SUPABASE_URL: "https://x.supabase.co",
      VITE_SUPABASE_ANON_KEY: "anon-key",
    };
    expect(parseEnv({ ...valid, OTHER: "x" })).toEqual(valid);
  });
});
