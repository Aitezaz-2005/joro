import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  displayNameSchema,
  forgotPasswordSchema,
  resetPasswordSchema,
  signInSchema,
  signUpSchema,
} from "./schemas";
import fixtureRaw from "../../../../test-fixtures/display-name-cases.json?raw";

interface Fixture {
  stringCases: { name: string; input: string; valid: boolean; expected?: string }[];
  nonStringCases: { name: string; input: unknown }[];
}

const fixture = JSON.parse(fixtureRaw) as Fixture;

// Reference predicate from Property 5, written independently of the schema.
function displayNameOracle(s: string): string | null {
  const trimmed = s.trim();
  const count = Array.from(trimmed).length;
  if (count < 1 || count > 80) return null;
  if (
    Array.from(trimmed).some((ch) => {
      const cp = ch.codePointAt(0) ?? 0;
      return cp <= 0x1f || (cp >= 0x7f && cp <= 0x9f);
    })
  )
    return null;
  return trimmed;
}

// Strings that mix printable text, spaces, control characters, and non-BMP code points.
const nameUnit = fc.oneof(
  { weight: 6, arbitrary: fc.constantFrom("a", "Z", "é", "ع", " ", "😀", "-") },
  { weight: 1, arbitrary: fc.constantFrom("\n", "\t", "\u0000", "\u007f", "\u0085", "\u001b") },
);
const nameArb = fc.oneof(
  fc.array(nameUnit, { maxLength: 90 }).map((u) => u.join("")),
  fc.integer({ min: 78, max: 83 }).map((n) => "😀".repeat(n)),
  fc
    .integer({ min: 78, max: 83 })
    .chain((n) => fc.constantFrom(" ", "\n", "").map((pad) => `${pad}${"a".repeat(n)}${pad}`)),
);

describe("Property 5: Display_Name validation (frontend half)", () => {
  // Validates: Requirements 7.8
  it.each(fixture.stringCases)("shared fixture: $name", ({ input, valid, expected }) => {
    const result = displayNameSchema.safeParse(input);
    expect(result.success).toBe(valid);
    if (valid && result.success) expect(result.data).toBe(expected);
  });

  it.each(fixture.nonStringCases)("shared fixture rejects non-string: $name", ({ input }) => {
    expect(displayNameSchema.safeParse(input).success).toBe(false);
  });

  it("accepts exactly the strings the reference predicate accepts, returning the trimmed form", () => {
    fc.assert(
      fc.property(nameArb, (s) => {
        const expected = displayNameOracle(s);
        const result = displayNameSchema.safeParse(s);
        expect(result.success).toBe(expected !== null);
        if (result.success) expect(result.data).toBe(expected);
      }),
      { numRuns: 300 },
    );
  });
});

// Property 16 helpers. Units are BMP characters, so UTF-16 length equals code point count.
const utf8Bytes = (s: string) => new TextEncoder().encode(s).length;
const pwUnit = fc.constantFrom("a", "Z", "7", "!", " ", "é", "€", "ع");
const passwordArb = fc.oneof(
  fc.array(pwUnit, { maxLength: 90 }).map((u) => u.join("")),
  fc.integer({ min: 10, max: 74 }).map((n) => "a".repeat(n)),
  fc.integer({ min: 34, max: 38 }).map((n) => "é".repeat(n)), // 2 bytes each: byte limit binds
  fc.integer({ min: 22, max: 26 }).map((n) => "€".repeat(n)), // 3 bytes each
);
const passwordOk = (p: string) => p.length >= 12 && p.length <= 72 && utf8Bytes(p) <= 72;

const label = fc.stringMatching(/^[a-z][a-z0-9]{0,40}$/);
const validEmailArb = fc
  .tuple(
    fc.stringMatching(/^[a-z0-9]{1,8}([._-][a-z0-9]{1,8}){0,3}$/),
    fc.array(label, { minLength: 1, maxLength: 7 }),
  )
  .map(([local, labels]) => `${local}@${labels.join(".")}.com`);
const invalidEmailArb = fc.oneof(
  fc.stringMatching(/^[a-z0-9]{1,20}$/), // no @
  fc.stringMatching(/^[a-z0-9]{1,10}@$/), // no domain
  fc.stringMatching(/^@[a-z]{1,10}\.com$/), // no local part
  fc.stringMatching(/^[a-z]{1,10} [a-z]{1,10}@example\.com$/), // inner space
  fc.constant(""),
);
const emailArb = fc.oneof(validEmailArb, invalidEmailArb);
const emailLengthOk = (e: string) => e.trim().length <= 254;
const emailSyntaxOk = (e: string) =>
  /^[a-z0-9]{1,8}([._-][a-z0-9]{1,8}){0,3}@([a-z][a-z0-9]{0,40}\.)+com$/.test(e);

describe("Property 16: frontend credential schemas match the stated rules", () => {
  // Validates: Requirements 1.2, 12.4, 12.7
  it("signUpSchema accepts iff email is valid and <= 254 chars and password is 12-72 chars and <= 72 bytes", () => {
    fc.assert(
      fc.property(emailArb, passwordArb, (email, password) => {
        const expected = emailSyntaxOk(email) && emailLengthOk(email) && passwordOk(password);
        expect(signUpSchema.safeParse({ email, password }).success).toBe(expected);
      }),
      { numRuns: 400 },
    );
  });

  it("rejects emails over 254 characters even when well formed", () => {
    const long = `a@${"b".repeat(60)}.${"c".repeat(60)}.${"d".repeat(60)}.${"e".repeat(60)}.${"f".repeat(10)}.com`;
    expect(long.length).toBeGreaterThan(254);
    expect(signUpSchema.safeParse({ email: long, password: "a".repeat(12) }).success).toBe(false);
    expect(forgotPasswordSchema.safeParse({ email: long }).success).toBe(false);
  });

  it("forgotPasswordSchema and signInSchema apply the same email rule", () => {
    fc.assert(
      fc.property(emailArb, (email) => {
        const expected = emailSyntaxOk(email) && emailLengthOk(email);
        expect(forgotPasswordSchema.safeParse({ email }).success).toBe(expected);
        expect(signInSchema.safeParse({ email, password: "x" }).success).toBe(expected);
      }),
      { numRuns: 200 },
    );
  });

  it("resetPasswordSchema accepts iff the password rule holds and the confirmation is equal", () => {
    fc.assert(
      fc.property(passwordArb, passwordArb, fc.boolean(), (password, other, same) => {
        const confirmPassword = same ? password : other;
        const expected = passwordOk(password) && password === confirmPassword;
        expect(resetPasswordSchema.safeParse({ password, confirmPassword }).success).toBe(expected);
      }),
      { numRuns: 400 },
    );
  });

  it("enforces the 72 byte limit separately from the 72 character limit", () => {
    const password = "é".repeat(37); // 37 characters, 74 bytes
    expect(signUpSchema.safeParse({ email: "a@example.com", password }).success).toBe(false);
    expect(
      signUpSchema.safeParse({ email: "a@example.com", password: "é".repeat(36) }).success,
    ).toBe(true);
  });
});
