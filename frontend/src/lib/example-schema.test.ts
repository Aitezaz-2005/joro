import { describe, expect, it } from "vitest";

import { exampleSchema } from "./example-schema";

describe("exampleSchema", () => {
  it("accepts valid input", () => {
    const result = exampleSchema.safeParse({ name: "Ada", message: "Hello" });
    expect(result.success).toBe(true);
  });

  it("rejects empty fields with field-level errors", () => {
    const result = exampleSchema.safeParse({ name: "  ", message: "" });
    expect(result.success).toBe(false);
    if (!result.success) {
      const errors = result.error.flatten().fieldErrors;
      expect(errors.name).toEqual(["Name is required"]);
      expect(errors.message).toEqual(["Message is required"]);
    }
  });

  it("rejects over-long values", () => {
    const result = exampleSchema.safeParse({ name: "a".repeat(101), message: "ok" });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.flatten().fieldErrors.name).toBeDefined();
    }
  });
});
