import * as fc from "fast-check";
import { describe, expect, it } from "vitest";

import { createApiClient } from "./client";

// Feature: 02-project-foundation, Property 13: API client request shape
// **Validates: Requirements 5.1, 5.2, 5.3**

type Captured = { url: string; init: RequestInit };

function fakeFetch(captured: Captured[]): typeof fetch {
  return ((url: string, init: RequestInit) => {
    captured.push({ url, init });
    return Promise.resolve(
      new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }),
    );
  }) as unknown as typeof fetch;
}

const baseUrlArb = fc.constantFrom("http://api.test", "http://api.test/", "https://x.example:8000");
const pathArb = fc
  .stringMatching(/^[a-z0-9_-]{0,12}(\/[a-z0-9_-]{1,12}){0,3}$/)
  .map((p) => `/${p}`);
const tokenArb = fc.option(fc.stringMatching(/^[A-Za-z0-9._~+/=-]{1,64}$/), { nil: undefined });
const bodyArb = fc.option(fc.jsonValue(), { nil: undefined });

describe("Property 13: API client request shape", () => {
  it("targets base URL + path, omits credentials, and sets headers per body and token", async () => {
    await fc.assert(
      fc.asyncProperty(
        baseUrlArb,
        pathArb,
        bodyArb,
        tokenArb,
        async (baseUrl, path, body, token) => {
          const captured: Captured[] = [];
          const client = createApiClient({ baseUrl, fetch: fakeFetch(captured) });
          await client.request(path, { method: "POST", body, token });

          expect(captured).toHaveLength(1);
          const { url, init } = captured[0]!;
          const headers = init.headers as Record<string, string>;

          expect(url).toBe(`${baseUrl.replace(/\/+$/, "")}${path}`);
          expect(init.credentials).toBe("omit");

          if (body !== undefined) {
            expect(headers["Content-Type"]).toBe("application/json");
            expect(init.body).toBe(JSON.stringify(body));
          } else {
            expect(headers["Content-Type"]).toBeUndefined();
            expect(init.body).toBeUndefined();
          }

          if (token !== undefined) {
            expect(headers["Authorization"]).toBe(`Bearer ${token}`);
          } else {
            expect(headers["Authorization"]).toBeUndefined();
          }
        },
      ),
      { numRuns: 100 },
    );
  });
});
