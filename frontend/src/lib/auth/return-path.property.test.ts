import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { safeReturnPath } from "./return-path";

const ORIGIN = "http://local.invalid";
const FALLBACK = "/dashboard";

const hostile = fc.oneof(
  fc.string(),
  fc.string().map((s) => `/${s}`),
  fc.string().map((s) => `//${s}`),
  fc.string().map((s) => `/\\${s}`),
  fc.string().map((s) => `https://${s}`),
  fc.string().map((s) => `javascript:${s}`),
  fc.string().map((s) => `/${s}\n//evil.example`),
  fc.stringMatching(/^\/[a-z0-9/_-]{0,20}(\?[a-z=&]{0,10})?(#[a-z]{0,5})?$/),
);

describe("safeReturnPath properties", () => {
  // Feature: 03-authentication-profiles, Property 14: Return path is always local
  // **Validates: Requirements 13.2**
  it("returns the input or the fallback, and never leaves the application origin", () => {
    fc.assert(
      fc.property(hostile, (raw) => {
        const result = safeReturnPath(raw, FALLBACK);
        if (result === FALLBACK) return;
        expect(result).toBe(raw);
        expect(result.startsWith("/")).toBe(true);
        expect(result.startsWith("//")).toBe(false);
        expect(result).not.toMatch(/[\\\p{Cc}]/u);
        expect(new URL(result, ORIGIN).origin).toBe(ORIGIN);
      }),
      { numRuns: 500 },
    );
  });

  it("returns the fallback for non-string input", () => {
    fc.assert(
      fc.property(
        fc.anything().filter((v) => typeof v !== "string"),
        (raw) => {
          expect(safeReturnPath(raw, FALLBACK)).toBe(FALLBACK);
        },
      ),
    );
  });
});
