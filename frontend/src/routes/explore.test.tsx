import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import type { PublicSearchEvent } from "@/lib/api/guest";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { ExploreRoute } from "./explore";

function event(overrides: Partial<PublicSearchEvent> = {}): PublicSearchEvent {
  return {
    id: "evt-1",
    title: "Robot Build Night",
    description: "Build a robot.",
    format: "physical",
    location: "Lab 3",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    cost_designation: "free",
    registration_state: "registration_open",
    timing_state: null,
    organization_slug: "robotics",
    organization_name: "Robotics Society",
    category_code: "professional",
    category_label: "Professional and academic",
    ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
    ...overrides,
  };
}

function page(items: PublicSearchEvent[], nextCursor: string | null = null) {
  return { items, next_cursor: nextCursor };
}

function show() {
  return renderRoute(<ExploreRoute />, { path: "/explore", url: "/explore" });
}

function lastPath(): string {
  const calls = mocks.apiFetch.mock.calls;
  return String(calls[calls.length - 1]?.[0]);
}

describe("explore events", () => {
  beforeEach(() => mocks.apiFetch.mockReset());
  afterEach(() => vi.unstubAllEnvs());

  it("lists real events without the Demo data badge", async () => {
    mocks.apiFetch.mockResolvedValue(page([event(), event({ id: "evt-2", title: "Debate" })]));
    show();
    expect(screen.getByText("Loading events...")).toBeTruthy();
    const list = await screen.findByRole("list", { name: "Events" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByText("Demo data")).toBeNull();
    expect(lastPath()).toBe("/public/events?limit=12");
    const view = screen.getByRole("link", { name: "View Robot Build Night" });
    expect(view.getAttribute("href")).toBe("/s/robotics/events/evt-1");
  });

  it("sends the search text and the category to the server", async () => {
    mocks.apiFetch.mockResolvedValue(page([event()]));
    show();
    await screen.findByRole("list", { name: "Events" });
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: " robot " } });
    await waitFor(() => expect(lastPath()).toBe("/public/events?q=robot&limit=12"));
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "sports" } });
    await waitFor(() => expect(lastPath()).toBe("/public/events?q=robot&category=sports&limit=12"));
  });

  it("has no city filter (there is no city in the data)", async () => {
    mocks.apiFetch.mockResolvedValue(page([event()]));
    show();
    await screen.findByRole("list", { name: "Events" });
    expect(screen.queryByLabelText("City")).toBeNull();
  });

  it("loads the next page with the cursor", async () => {
    mocks.apiFetch
      .mockResolvedValueOnce(page([event()], "cursor-2"))
      .mockResolvedValueOnce(page([event({ id: "evt-9", title: "Second page" })]));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Show more events" }));
    expect(await screen.findByText("Second page")).toBeTruthy();
    expect(lastPath()).toBe("/public/events?cursor=cursor-2&limit=12");
    expect(screen.queryByRole("button", { name: "Show more events" })).toBeNull();
  });

  it("marks full and closed events", async () => {
    mocks.apiFetch.mockResolvedValue(
      page([
        event({
          id: "full",
          title: "Full one",
          ticket_types: [{ name: "G", price_minor: 0, currency: "PKR", is_available: false }],
        }),
        event({ id: "closed", title: "Closed one", registration_state: "registration_closed" }),
      ]),
    );
    show();
    await screen.findByRole("list", { name: "Events" });
    expect(screen.getByText("Full")).toBeTruthy();
    expect(screen.getByText("Closed")).toBeTruthy();
  });

  it("shows the no-match state and clears the filters", async () => {
    mocks.apiFetch.mockResolvedValue(page([]));
    show();
    expect(await screen.findByTestId("explore-empty")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "zzz" } });
    expect(await screen.findByTestId("explore-no-match")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect((screen.getByLabelText("Search") as HTMLInputElement).value).toBe("");
    expect(await screen.findByTestId("explore-empty")).toBeTruthy();
  });

  it("shows an error with retry when the server fails and the demo flag is off", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError({ status: 0, code: "network_error", message: "Network request failed." }),
    );
    mocks.apiFetch.mockResolvedValue(page([event()]));
    show();
    expect(await screen.findByTestId("explore-error")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("list", { name: "Events" })).toBeTruthy();
  });

  it("falls back to demo events with the badge only when the flag is on", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
    show();
    expect(await screen.findByText("Tree Planting Drive")).toBeTruthy();
    expect(screen.getByText("Demo data")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    mocks.apiFetch.mockResolvedValue(page([event()]));
    const { container } = show();
    await screen.findByRole("list", { name: "Events" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
