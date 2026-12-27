import * as fc from "fast-check";
import { describe, expect, it } from "vitest";

import fixture from "../../test/fixtures/error-envelopes.json";
import {
  apiErrorFromEnvelope,
  envelopeFromApiError,
  errorEnvelopeSchema,
  type ErrorEnvelope,
} from "./errors";

// Feature: project-foundation, Property 15: Error envelope round trip
// **Validates: Requirements 5.8**

const detailArb = fc.record({
  loc: fc.array(fc.oneof(fc.string(), fc.integer()), { maxLength: 4 }),
  msg: fc.string(),
});

const bodyArb = fc.record(
  {
    code: fc.string(),
    message: fc.string(),
    request_id: fc.string(),
    details: fc.option(fc.array(detailArb, { maxLength: 3 }), { nil: null }),
  },
  { requiredKeys: ["code", "message", "request_id"] },
);

const envelopeArb: fc.Arbitrary<ErrorEnvelope> = fc.record({ error: bodyArb });

const statusArb = fc.integer({ min: 400, max: 599 });

describe("Property 15: error envelope round trip", () => {
  it("converts any valid envelope to an ApiError and back unchanged", () => {
    fc.assert(
      fc.property(statusArb, envelopeArb, (status, env) => {
        const err = apiErrorFromEnvelope(status, env);
        expect(err.status).toBe(status);
        expect(envelopeFromApiError(err)).toEqual(env);
      }),
    );
  });

  it("round-trips every shared fixture envelope", () => {
    expect(fixture.length).toBeGreaterThan(0);
    for (const raw of fixture) {
      const env = errorEnvelopeSchema.parse(raw);
      expect(envelopeFromApiError(apiErrorFromEnvelope(500, env))).toEqual(raw);
    }
  });
});
