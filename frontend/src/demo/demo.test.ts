import * as fc from "fast-check";
import { afterEach, describe, expect, it, vi } from "vitest";
import { generateTicketToken } from "./tickets";

// Feature: 08-frontend-first, Property 4: Ticket tokens contain no personal data
// Validates: Requirements 3.2
describe("ticket tokens", () => {
  it("never contain the holder name or email and match the token format", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 8, maxLength: 30 }), fc.emailAddress(), (name, email) => {
        const token = generateTicketToken();
        return /^[A-Za-z0-9_-]{43}$/.test(token) && !token.includes(name) && !token.includes(email);
      }),
      { numRuns: 100 },
    );
  });
});

describe("demo source with the flag off", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("reports unavailable and never imports the demo module", async () => {
    vi.resetModules();
    const marker = vi.fn();
    vi.doMock("@/demo", () => {
      marker();
      return {};
    });
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    const { loadDemo, isDemoUnavailable } = await import("@/lib/data/demo-source");
    await expect(loadDemo()).rejects.toSatisfy(isDemoUnavailable);
    expect(marker).not.toHaveBeenCalled();
    vi.doUnmock("@/demo");
  });

  it("loads the demo module when the flag is true", async () => {
    vi.resetModules();
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    const { loadDemo } = await import("@/lib/data/demo-source");
    const demo = await loadDemo();
    expect(demo.listExploreEvents().length).toBeGreaterThan(0);
    expect(demo.dashboardNumbers().length).toBeLessThanOrEqual(4);
    expect(demo.TEAM_ROLES.map((role) => role.label)).toEqual([
      "Owner",
      "Manager",
      "Check-in Staff",
    ]);
  });
});
