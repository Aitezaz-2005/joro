import * as fc from "fast-check";
import { describe, expect, it } from "vitest";

import { createApiClient } from "./client";
import { ApiError } from "./errors";

// Feature: project-foundation, Property 14: API client error mapping
// **Validates: Requirements 5.4, 5.5**

// Statuses that the Response constructor accepts with a body and that are not 2xx.
const statusArb = fc.integer({ min: 300, max: 599 }).filter((s) => s !== 304);

const detailArb = fc.record({
  loc: fc.array(fc.oneof(fc.string(), fc.integer()), { maxLength: 4 }),
  msg: fc.string(),
});

const envelopeArb = fc.record(
  {
    error: fc.record(
      {
        code: fc.string(),
        message: fc.string(),
        request_id: fc.string(),
        details: fc.option(fc.array(detailArb, { maxLength: 3 }), { nil: null }),
      },
      { requiredKeys: ["code", "message", "request_id"] },
    ),
  },
  { requiredKeys: ["error"] },
);

// Bodies that are valid JSON but never a valid Error_Envelope (no `error` object).
const nonEnvelopeJsonArb = fc.oneof(
  fc.constant(null),
  fc.integer(),
  fc.string(),
  fc.array(fc.integer(), { maxLength: 3 }),
  fc.record({ detail: fc.string() }),
  fc.record({ error: fc.oneof(fc.string(), fc.integer(), fc.constant(null)) }),
  fc.record({ error: fc.record({ code: fc.integer(), message: fc.string() }) }),
  fc.record({ error: fc.record({ code: fc.string(), message: fc.string() }) }),
);

const nonJsonArb = fc.string().filter((s) => {
  try {
    JSON.parse(s);
    return false;
  } catch {
    return true;
  }
});

async function failWith(status: number, text: string): Promise<unknown> {
  const fetchFn = (() => Promise.resolve(new Response(text, { status }))) as typeof fetch;
  const client = createApiClient({ baseUrl: "http://api.test", fetch: fetchFn });
  return client.request("/x").then(
    () => {
      throw new Error("expected request to reject");
    },
    (e: unknown) => e,
  );
}

describe("Property 14: API client error mapping", () => {
  it("carries all envelope fields for a valid Error_Envelope body", async () => {
    await fc.assert(
      fc.asyncProperty(statusArb, envelopeArb, async (status, env) => {
        const err = await failWith(status, JSON.stringify(env));
        expect(err).toBeInstanceOf(ApiError);
        const e = err as ApiError;
        expect(e.status).toBe(status);
        expect(e.code).toBe(env.error.code);
        expect(e.message).toBe(env.error.message);
        expect(e.request_id).toBe(env.error.request_id);
        expect(e.details).toEqual(env.error.details ?? null);
      }),
      { numRuns: 100 },
    );
  });

  it("uses unexpected_response for valid JSON that is not an envelope", async () => {
    await fc.assert(
      fc.asyncProperty(statusArb, nonEnvelopeJsonArb, async (status, body) => {
        const err = await failWith(status, JSON.stringify(body));
        expect(err).toBeInstanceOf(ApiError);
        expect(err).toMatchObject({ status, code: "unexpected_response" });
      }),
      { numRuns: 100 },
    );
  });

  it("uses unexpected_response for non-JSON bodies", async () => {
    await fc.assert(
      fc.asyncProperty(statusArb, nonJsonArb, async (status, text) => {
        const err = await failWith(status, text);
        expect(err).toBeInstanceOf(ApiError);
        expect(err).toMatchObject({ status, code: "unexpected_response" });
      }),
      { numRuns: 100 },
    );
  });
});
