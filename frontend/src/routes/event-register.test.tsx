import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { RateLimitedError } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { PublicEvent } from "@/lib/api/events";
import { loadTickets } from "@/lib/tickets/device-tickets";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { EventRegisterRoute, registrationErrorMessage } from "./event-register";

const TOKEN = "A".repeat(43);

function publicEvent(overrides: Partial<PublicEvent> = {}): PublicEvent {
  return {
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
    ...overrides,
  };
}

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

/** The event GET answers with `event`; the registration POST runs `post`. */
function serve(event: PublicEvent, post: () => unknown) {
  mocks.apiFetch.mockImplementation((_path: string, options?: { method?: string }) => {
    if (options?.method === "POST") return Promise.resolve().then(post);
    return Promise.resolve(event);
  });
}

describe("event registration", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mocks.apiFetch.mockReset();
  });
  afterEach(() => vi.unstubAllEnvs());

  it("shows field errors for an empty name and an invalid email, and does not submit", async () => {
    serve(publicEvent(), () => {
      throw new Error("must not be called");
    });
    show("chess", "evt-1");
    await screen.findByLabelText("Name");
    fill("   ", "not-an-email");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    expect(await screen.findByText("Enter your name.")).toBeTruthy();
    expect(screen.getByText("Enter a valid email address.")).toBeTruthy();
    expect(mocks.apiFetch.mock.calls.some(([, o]) => o?.method === "POST")).toBe(false);
  });

  it("registers with name and email only, saves the ticket and opens the private link", async () => {
    serve(publicEvent(), () => ({
      registration_id: "reg-1",
      status: "confirmed",
      ticket_token: TOKEN,
    }));
    show("chess", "evt-1");
    await screen.findByLabelText("Name");
    fill("Ayesha Noor", "ayesha@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/tickets"));
    const post = mocks.apiFetch.mock.calls.find(([, o]) => o?.method === "POST");
    expect(post?.[0]).toBe("/public/organizations/chess/events/evt-1/registrations");
    expect(post?.[1]?.body).toEqual({ name: "Ayesha Noor", email: "ayesha@example.org" });
    const saved = loadTickets();
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({
      token: TOKEN,
      registrationId: "reg-1",
      holderName: "Ayesha Noor",
      eventTitle: "Spring Meetup",
    });
    expect(JSON.stringify(saved)).not.toContain("ayesha@example.org");
  });

  it("shows the organizer message for a paid event and no form", async () => {
    serve(
      publicEvent({
        cost_designation: "paid",
        ticket_types: [{ name: "General", price_minor: 5000, currency: "PKR", is_available: true }],
      }),
      () => undefined,
    );
    show("chess", "evt-1");
    const closed = await screen.findByTestId("register-closed");
    expect(closed.textContent).toContain("Payment is arranged with the organizer");
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows a clear message for a duplicate without saving a ticket", async () => {
    serve(publicEvent(), () => {
      throw new ApiError({ status: 409, code: "already_registered", message: "x" });
    });
    show("chess", "evt-1");
    await screen.findByLabelText("Name");
    fill("Ayesha Noor", "ayesha@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    expect((await screen.findByRole("alert")).textContent).toContain("cannot be registered");
    expect(loadTickets()).toEqual([]);
  });

  it("maps every server outcome to one sentence", () => {
    const err = (code: string) => new ApiError({ status: 409, code, message: "x" });
    expect(registrationErrorMessage(err("payment_arranged_with_organizer"))).toContain("organizer");
    expect(registrationErrorMessage(err("event_full"))).toBe("This event is full.");
    expect(registrationErrorMessage(err("registration_closed"))).toContain("closed");
    expect(registrationErrorMessage(err("not_found"))).toContain("not open");
    expect(
      registrationErrorMessage(
        new RateLimitedError({ status: 429, code: "rate_limited", message: "x" }, 30),
      ),
    ).toContain("Too many");
    expect(registrationErrorMessage(new Error("x"))).toBe("Could not register. Try again.");
  });

  it("registers a demo event in the demo layer only when the flag is on", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    mocks.apiFetch.mockRejectedValue(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
    show("demo-robotics-society", "demo-event-1");
    await screen.findByLabelText("Name");
    fill("Ayesha Noor", "ayesha@example.org");
    fireEvent.click(screen.getByRole("button", { name: "Get my ticket" }));
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/tickets"));
    expect(mocks.apiFetch.mock.calls.some(([, o]) => o?.method === "POST")).toBe(false);
    expect(loadTickets()).toHaveLength(1);
  });

  it("shows no form for a full event", async () => {
    serve(
      publicEvent({
        ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: false }],
      }),
      () => undefined,
    );
    show("chess", "evt-1");
    expect(await screen.findByTestId("register-closed")).toBeTruthy();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows an error state when the event cannot be loaded", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    mocks.apiFetch.mockRejectedValue(
      new ApiError({ status: 404, code: "not_found", message: "Not found." }),
    );
    show("chess", "missing");
    expect(await screen.findByTestId("register-error")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    serve(publicEvent(), () => undefined);
    const { container } = show("chess", "evt-1");
    await screen.findByLabelText("Name");
    expect((await axe(container)).violations).toEqual([]);
  });
});
