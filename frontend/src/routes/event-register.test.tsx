import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import { loadTickets } from "@/lib/tickets/device-tickets";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { EventRegisterRoute } from "./event-register";

function show(slug: string, id: string) {
  return renderRoute(<EventRegisterRoute />, {
    path: "/s/:slug/events/:eventId/register",
    url: `/s/${slug}/events/${id}/register`,
  });
}

function fill(name: string, email: string) {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
}

describe("event registration", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mocks.apiFetch.mockReset();
    mocks.apiFetch.mockRejectedValue(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
  });
  afterEach(() => vi.unstubAllEnvs());

  it("shows field errors for an empty name and an invalid email, and does not submit", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show("demo-robotics-society", "demo-event-1");
    await screen.findByLabelText("Name");
    fill("   ", "not-an-email");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    expect(await screen.findByText("Enter your name.")).toBeTruthy();
    expect(screen.getByText("Enter a valid email address.")).toBeTruthy();
    expect(loadTickets()).toEqual([]);
    expect(screen.getByTestId("location").textContent).toBe(
      "/s/demo-robotics-society/events/demo-event-1/register",
    );
  });

  it("saves the ticket on this device and opens the ticket page", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show("demo-robotics-society", "demo-event-1");
    await screen.findByLabelText("Name");
    fill("Ayesha Noor", "ayesha@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    await waitFor(() =>
      expect(screen.getByTestId("location").textContent).toMatch(/^\/tickets\/[A-Za-z0-9_-]{43}$/),
    );
    const saved = loadTickets();
    expect(saved).toHaveLength(1);
    expect(saved[0]?.holderName).toBe("Ayesha Noor");
    expect(JSON.stringify(saved)).not.toContain("ayesha@example.org");
  });

  it("explains that registration is unavailable when the demo flag is off", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    mocks.apiFetch.mockResolvedValue({
      id: "evt-1",
      title: "Spring Meetup",
      description: "",
      format: "physical",
      location: null,
      starts_at: "2030-05-01T10:00:00Z",
      ends_at: "2030-05-01T12:00:00Z",
      cost_designation: "free",
      registration_state: "registration_open",
      timing_state: null,
      ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
    });
    show("chess", "evt-1");
    await screen.findByLabelText("Name");
    fill("Ayesha Noor", "ayesha@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    expect((await screen.findByRole("alert")).textContent).toContain("not available yet");
    expect(loadTickets()).toEqual([]);
  });

  it("shows no form for a full event", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show("demo-debating-club", "demo-event-2");
    expect(await screen.findByTestId("register-closed")).toBeTruthy();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows an error state when the event cannot be loaded", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    show("chess", "missing");
    expect(await screen.findByTestId("register-error")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    const { container } = show("demo-robotics-society", "demo-event-1");
    await screen.findByLabelText("Name");
    expect((await axe(container)).violations).toEqual([]);
  });
});
