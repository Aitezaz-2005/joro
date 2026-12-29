import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { OrganizationPageRoute } from "./organization-page";

const ORGANIZATION = {
  slug: "chess",
  name: "Chess Circle",
  description: "We play chess on Fridays.",
  category_code: "community",
  category_label: "Community",
  logo_path: null,
};

const EVENT = {
  id: "evt-1",
  title: "Spring Meetup",
  description: "",
  format: "physical",
  location: "Main hall",
  starts_at: "2030-05-01T10:00:00Z",
  ends_at: "2030-05-01T12:00:00Z",
  cost_designation: "free",
  registration_state: "registration_open",
  timing_state: null,
  ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
};

function respond(events: unknown[] = [EVENT]) {
  mocks.apiFetch.mockImplementation((path?: string) =>
    Promise.resolve(
      String(path).endsWith("/events") ? { items: events, next_cursor: null } : ORGANIZATION,
    ),
  );
}

function show(slug = "chess") {
  return renderRoute(<OrganizationPageRoute />, { path: "/s/:slug", url: `/s/${slug}` });
}

describe("organization public page", () => {
  beforeEach(() => mocks.apiFetch.mockReset());
  afterEach(() => vi.unstubAllEnvs());

  it("shows loading, then the organization and its events from the real API", async () => {
    respond();
    show();
    expect(screen.getByText("Loading organization...")).toBeTruthy();
    expect(await screen.findByRole("heading", { level: 1, name: "Chess Circle" })).toBeTruthy();
    const link = await screen.findByRole("link", { name: "Spring Meetup" });
    expect(link.getAttribute("href")).toBe("/s/chess/events/evt-1");
    expect(screen.queryByText("Demo data")).toBeNull();
  });

  it("shows an empty state when there are no events", async () => {
    respond([]);
    show();
    expect(await screen.findByTestId("organization-events-empty")).toBeTruthy();
  });

  it("shows a not-found state for an unknown organization", async () => {
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
    show("missing");
    expect(await screen.findByTestId("organization-not-found")).toBeTruthy();
  });

  it("shows an error state with retry", async () => {
    mocks.apiFetch.mockRejectedValueOnce(new Error("network"));
    show();
    expect(await screen.findByTestId("organization-error")).toBeTruthy();
    respond();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Chess Circle" })).toBeTruthy();
  });

  it("shows demo events with the badge when the flag is on and the organization is a demo one", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
    show("demo-robotics-society");
    expect(await screen.findByRole("heading", { level: 1, name: "Robotics Society" })).toBeTruthy();
    expect(screen.getByText("Demo data")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    respond();
    const { container } = show();
    await screen.findByRole("link", { name: "Spring Meetup" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
