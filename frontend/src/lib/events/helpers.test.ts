import * as fc from "fast-check";
import { describe, expect, it } from "vitest";

import { formatMinor, minorToPkrInput, parsePkrToMinor } from "./money";
import { eventDisplayState } from "./state-labels";
import { localInputToUtcIso, utcIsoToLocalInput } from "./time";

describe("parsePkrToMinor", () => {
  it.each([
    ["1500", 150000],
    ["1,500.5", 150050],
    ["0.07", 7],
    [".5", 50],
    ["  20.00 ", 2000],
  ])("parses %s", (text, minor) => {
    expect(parsePkrToMinor(text)).toBe(minor);
  });

  it.each(["", ".", "-1", "1.234", "1,50", "abc", "1e3", "99999999999999999"])(
    "rejects %s",
    (text) => {
      expect(parsePkrToMinor(text)).toBeNull();
    },
  );

  it("round-trips through the input text", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 10 ** 12 }), (minor) => {
        expect(parsePkrToMinor(minorToPkrInput(minor))).toBe(minor);
      }),
    );
  });
});

describe("formatMinor", () => {
  it("groups thousands and pads decimals", () => {
    expect(formatMinor(0, "PKR")).toBe("PKR 0.00");
    expect(formatMinor(5, "PKR")).toBe("PKR 0.05");
    expect(formatMinor(123456789, "PKR")).toBe("PKR 1,234,567.89");
  });
});

describe("formatMinor properties", () => {
  it("rejects negative and non-integer amounts", () => {
    expect(() => formatMinor(-1)).toThrow(RangeError);
    expect(() => formatMinor(1.5)).toThrow(RangeError);
  });

  it("formatted text parses back to the same minor units", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 10 ** 12 }), (minor) => {
        const text = formatMinor(minor, "PKR").replace("PKR ", "");
        expect(parsePkrToMinor(text)).toBe(minor);
      }),
    );
  });
});

describe("time helper properties", () => {
  it("local input survives a UTC round trip", () => {
    fc.assert(
      fc.property(
        fc.date({ min: new Date(2000, 0, 1), max: new Date(2100, 0, 1), noInvalidDate: true }),
        (d) => {
          const local = utcIsoToLocalInput(d.toISOString());
          const iso = localInputToUtcIso(local);
          // DST gaps can make a wall-clock value nonexistent; skip those.
          if (iso !== null) expect(utcIsoToLocalInput(iso)).toBe(local);
        },
      ),
    );
  });
});

describe("time helpers", () => {
  it("round-trips local input values", () => {
    expect(utcIsoToLocalInput(localInputToUtcIso("2026-03-04T09:30")!)).toBe("2026-03-04T09:30");
  });

  it("rejects malformed and overflowed values", () => {
    expect(localInputToUtcIso("")).toBeNull();
    expect(localInputToUtcIso("2026-02-31T10:00")).toBeNull();
    expect(utcIsoToLocalInput("nope")).toBe("");
  });
});

describe("eventDisplayState", () => {
  it("prefers timing, then registration, then stored state", () => {
    const base = { status: "published", registration_state: "registration_open" } as const;
    expect(eventDisplayState({ ...base, timing_state: "ongoing" }).label).toBe("Ongoing");
    expect(eventDisplayState({ ...base, timing_state: null }).label).toBe("Registration open");
    expect(
      eventDisplayState({ status: "cancelled", registration_state: null, timing_state: null }).tone,
    ).toBe("error");
  });
});
