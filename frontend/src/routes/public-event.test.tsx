import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import type { PublicEvent } from "@/lib/api/events";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { PublicEventRoute } from "./public-event";

function publicEvent(overrides: Partial<PublicEvent> = {}): PublicEvent {
  return {
    id: "evt-1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    location: "Main hall",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    cost_designation: "free",
    registration_state: "registration_open",
    timing_state: null,
    ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
    ...overrides,
  };
}

function notFound() {
  return new ApiError({ status: 404, code: "not_found", message: "Not found." });
}

function show(slug = "chess", id = "evt-1") {
  return renderRoute(<PublicEventRoute />, {
    path: "/s/:slug/events/:eventId",
    url: `/s/${slug}/events/${id}`,
  });
}

describe("event page", () => {
  beforeEach(() => mocks.apiFetch.mockReset());
  afterEach(() => vi.unstubAllEnvs());

  it("shows loading, then an open event with a Register link", async () => {
    mocks.apiFetch.mockResolvedValue(publicEvent());
    show();
    expect(screen.getByText("Loading event...")).toBeTruthy();
    expect(await screen.findByRole("heading", { level: 1, name: "Spring Meetup" })).toBeTruthy();
    expect(screen.getByText("Open for registration")).toBeTruthy();
    const register = screen.getByRole("link", { name: "Register" });
    expect(register.getAttribute("href")).toBe("/s/chess/events/evt-1/register");
    expect(screen.queryByText("Demo data")).toBeNull();
  });

  it("disables registration when the event is full", async () => {
    mocks.apiFetch.mockResolvedValue(
      publicEvent({
        ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: false }],
      }),
    );
    show();
    const button = await screen.findByRole("button", { name: "Register" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("event-reason").textContent).toBe("This event is full.");
    expect(screen.queryByRole("link", { name: "Register" })).toBeNull();
  });

  it("disables registration when registration is closed", async () => {
    mocks.apiFetch.mockResolvedValue(publicEvent({ registration_state: "registration_closed" }));
    show();
    const button = await screen.findByRole("button", { name: "Register" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("event-reason").textContent).toBe("Registration is closed.");
  });

  it("shows a not-found state for an unknown event", async () => {
    mocks.apiFetch.mockRejectedValueOnce(notFound());
    show();
    expect(await screen.findByTestId("public-event-not-found")).toBeTruthy();
  });

  it("shows an error state with retry", async () => {
    mocks.apiFetch.mockRejectedValueOnce(new Error("network"));
    show();
    expect(await screen.findByTestId("public-event-error")).toBeTruthy();
    mocks.apiFetch.mockResolvedValue(publicEvent());
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Spring Meetup" })).toBeTruthy();
  });

  it("falls back to a demo event, with the badge, when the flag is on", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    mocks.apiFetch.mockRejectedValueOnce(notFound());
    show("demo-robotics-society", "demo-event-1");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Robot Build Night" }),
    ).toBeTruthy();
    expect(screen.getByText("Demo data")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    mocks.apiFetch.mockResolvedValue(publicEvent());
    const { container } = show();
    await screen.findByRole("heading", { level: 1, name: "Spring Meetup" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
