import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  AUTH_MESSAGE_KEYS,
  mapAuthError,
  type AuthErrorContext,
  type AuthErrorKind,
} from "./errors";

const KINDS: AuthErrorKind[] = [
  "invalid_credentials",
  "email_not_confirmed",
  "user_exists",
  "weak_password",
  "invalid_email",
  "rate_limited",
  "network",
  "server",
  "link_invalid",
  "unknown",
];
const CONTEXTS: AuthErrorContext[] = [
  "sign_in",
  "sign_up",
  "reset_request",
  "reset_update",
  "verify",
];

const kindArb = fc.constantFrom(...KINDS);
const contextArb = fc.constantFrom(...CONTEXTS);

describe("mapAuthError properties", () => {
  // Feature: 03-authentication-profiles, Property 17: Authentication error mapping is closed and non-revealing
  // **Validates: Requirements 1.5, 2.2, 11.2**
  it("returns a key from the closed set with fixed text for every kind and context", () => {
    const texts = new Map<string, string>();
    fc.assert(
      fc.property(kindArb, contextArb, (kind, context) => {
        const result = mapAuthError(kind, context);
        expect(AUTH_MESSAGE_KEYS).toContain(result.key);
        expect(result.text.length).toBeGreaterThan(0);
        const seen = texts.get(result.key);
        if (seen !== undefined) expect(result.text).toBe(seen);
        texts.set(result.key, result.text);
        // Output never echoes the input kind identifiers.
        expect(result.text).not.toContain(kind);
        expect(result.text).not.toMatch(/_/);
      }),
    );
  });

  it("ignores any extra provider text passed alongside the kind", () => {
    fc.assert(
      fc.property(kindArb, contextArb, fc.string({ minLength: 3 }), (kind, context, junk) => {
        const loose = mapAuthError as (
          k: AuthErrorKind,
          c: AuthErrorContext,
          extra?: string,
        ) => {
          key: string;
          text: string;
        };
        const result = loose(kind, context, junk);
        expect(result).toEqual(mapAuthError(kind, context));
        if (!/^\s*$/.test(junk) && junk.length >= 12) expect(result.text).not.toContain(junk);
      }),
    );
  });

  it("gives the identical sign_in text for credential, confirmation, existence, and unknown errors", () => {
    const sameKinds: AuthErrorKind[] = [
      "invalid_credentials",
      "email_not_confirmed",
      "user_exists",
      "unknown",
    ];
    const reference = mapAuthError("invalid_credentials", "sign_in");
    expect(reference.key).toBe("generic_sign_in");
    fc.assert(
      fc.property(fc.constantFrom(...sameKinds), (kind) => {
        expect(mapAuthError(kind, "sign_in")).toEqual(reference);
      }),
    );
  });
});
