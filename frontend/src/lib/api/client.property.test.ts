import * as fc from "fast-check";
import { afterEach, describe, expect, it } from "vitest";
import { apiFetch, configureApiFetch } from "./client";

afterEach(() => configureApiFetch());

const label = fc.stringMatching(/^[a-z][a-z0-9]{2,8}$/);
const host = fc.tuple(label, label).map(([a, b]) => `${a}.${b}.example`);
const origin = fc
  .tuple(
    fc.constantFrom("https", "http"),
    host,
    fc.option(fc.integer({ min: 1025, max: 65000 }), { nil: undefined }),
  )
  .map(([scheme, h, port]) => `${scheme}://${h}${port ? `:${port}` : ""}`);

// API base is an origin, optionally followed by a path that may or may not be /api/v1.
const apiBase = fc
  .tuple(origin, fc.constantFrom("", "/api/v1", "/api/v10", "/other", "/api"))
  .map(([o, p]) => `${o}${p}`);

const pathArb = fc.oneof(
  label.map((l) => `/${l}`),
  label.map((l) => `/../${l}`),
  label.map((l) => `/api/v1/${l}`),
  label.map((l) => `@${l}.evil.example/x`),
  label.map((l) => `/${l}?next=https://evil.example`),
  label.map((l) => `.${l}.evil.example/`),
);

async function run(base: string, path: string): Promise<{ url: string; auth: string | undefined }> {
  let seen: { url: string; auth: string | undefined } = { url: "", auth: undefined };
  configureApiFetch({
    apiBase: async () => base,
    getToken: async () => "secret-token",
    refresh: async () => null,
    signOut: async () => undefined,
    fetch: (async (input: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      seen = { url: String(input), auth: headers["Authorization"] };
      return new Response("{}", { status: 200 });
    }) as typeof fetch,
  });
  await apiFetch(path);
  return seen;
}

describe("apiFetch bearer token properties", () => {
  // Feature: 03-authentication-profiles, Property 15: The bearer token goes only to the API base
  // **Validates: Requirements 13.4**
  it("attaches Authorization iff the final URL has the API base origin and a /api/v1 path", async () => {
    await fc.assert(
      fc.asyncProperty(apiBase, pathArb, async (base, path) => {
        const { url, auth } = await run(base, path);
        let expected = false;
        try {
          const target = new URL(url);
          expected =
            target.origin === new URL(base).origin &&
            (target.pathname === "/api/v1" || target.pathname.startsWith("/api/v1/"));
        } catch {
          expected = false;
        }
        expect(auth !== undefined).toBe(expected);
        if (expected) expect(auth).toBe("Bearer secret-token");
      }),
      { numRuns: 200 },
    );
  });

  it("attaches the token for ordinary paths under a /api/v1 base", async () => {
    await fc.assert(
      fc.asyncProperty(origin, label, async (o, l) => {
        const { auth } = await run(`${o}/api/v1`, `/${l}`);
        expect(auth).toBe("Bearer secret-token");
      }),
      { numRuns: 50 },
    );
  });
});
