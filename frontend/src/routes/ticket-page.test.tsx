import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import type { PublicTicket } from "@/lib/api/guest";
import { loadTickets, saveTicket } from "@/lib/tickets/device-tickets";
import { renderRoute } from "@/test/render-route";

vi.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value, title }: { value: string; title?: string }) => (
    <svg role="img" aria-label={title ?? "QR"} data-value={value} />
  ),
}));

const mocks = vi.hoisted(() => ({ apiFetch: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { TicketPageRoute } from "./ticket-page";

const TOKEN = "A".repeat(43);

function live(overrides: Partial<PublicTicket> = {}): PublicTicket {
  return {
    registration_id: "reg-1",
    ticket_token: TOKEN,
    status: "confirmed",
    event_title: "Spring Meetup",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    format: "physical",
    location: "Main hall",
    organization_name: "Chess Club",
    holder_name: "Ayesha Noor",
    ...overrides,
  };
}

function saveLocal() {
  saveTicket({
    token: TOKEN,
    registrationId: "reg-1",
    eventId: "e1",
    eventTitle: "Spring Meetup (saved)",
    startsAt: "2030-05-01T10:00:00Z",
    holderName: "Ayesha Noor",
    savedAt: "2030-04-01T00:00:00Z",
  });
}

function show(token = TOKEN) {
  return renderRoute(<TicketPageRoute />, { path: "/tickets", url: `/tickets#${token}` });
}

const notFound = () => new ApiError({ status: 404, code: "not_found", message: "Not found." });
const offline = () =>
  new ApiError({ status: 0, code: "network_error", message: "Network request failed." });

describe("ticket page", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mocks.apiFetch.mockReset();
  });
  afterEach(() => vi.unstubAllEnvs());

  it("looks the ticket up with the token in the body and shows the QR code", async () => {
    mocks.apiFetch.mockResolvedValue(live());
    show();
    expect(screen.getByText("Loading your ticket...")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Spring Meetup" })).toBeTruthy();
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      "/public/tickets/lookup",
      expect.objectContaining({ method: "POST", body: { token: TOKEN } }),
    );
    const qr = screen.getByRole("img", { name: "QR ticket for Spring Meetup" });
    expect(qr.getAttribute("data-value")).toBe(TOKEN);
    expect(screen.getByText("Ayesha Noor")).toBeTruthy();
    expect(screen.queryByText("Demo data")).toBeNull();
  });

  it("shows not found for an unknown or cancelled ticket, even if saved on the device", async () => {
    saveLocal();
    mocks.apiFetch.mockRejectedValue(notFound());
    show();
    expect(await screen.findByTestId("ticket-not-found")).toBeTruthy();
    const empty = screen.getByTestId("ticket-not-found");
    expect(within(empty).getByRole("link", { name: "My tickets" })).toBeTruthy();
  });

  it("shows the copy saved on this device when the server cannot be reached", async () => {
    saveLocal();
    mocks.apiFetch.mockRejectedValue(offline());
    show();
    expect(await screen.findByRole("heading", { name: "Spring Meetup (saved)" })).toBeTruthy();
    expect(screen.getByTestId("ticket-offline")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Cancel my registration" })).toBeNull();
  });

  it("cancels through the link and removes the ticket from the device", async () => {
    saveLocal();
    mocks.apiFetch.mockImplementation((path: string) => {
      if (path === "/public/tickets/lookup") return Promise.resolve(live());
      // The cancel route answers 204; apiFetch reports an empty body as status 204.
      return Promise.reject(
        new ApiError({ status: 204, code: "unexpected_response", message: "" }),
      );
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel my registration" }));
    expect(screen.getByTestId("ticket-cancel-confirm")).toBeTruthy();
    mocks.apiFetch.mockImplementation((path: string) => {
      if (path === "/public/tickets/lookup") return Promise.reject(notFound());
      return Promise.reject(
        new ApiError({ status: 204, code: "unexpected_response", message: "" }),
      );
    });
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel" }));
    expect(await screen.findByTestId("ticket-not-found")).toBeTruthy();
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      "/public/registrations/reg-1/cancel",
      expect.objectContaining({ method: "POST", body: { token: TOKEN } }),
    );
    expect(loadTickets()).toEqual([]);
  });

  it("explains a cancel refused because the ticket was already used", async () => {
    mocks.apiFetch.mockImplementation((path: string) => {
      if (path === "/public/tickets/lookup") return Promise.resolve(live());
      return Promise.reject(
        new ApiError({ status: 409, code: "registration_checked_in", message: "x" }),
      );
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel my registration" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel" }));
    expect((await screen.findByRole("alert")).textContent).toContain("already used");
  });

  it("moves an old path link to the fragment form", async () => {
    mocks.apiFetch.mockResolvedValue(live());
    renderRoute(<TicketPageRoute />, { path: "/tickets/:token", url: `/tickets/${TOKEN}` });
    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/tickets"));
  });

  it("shows not found for an empty link", async () => {
    renderRoute(<TicketPageRoute />, { path: "/tickets", url: "/tickets" });
    expect(await screen.findByTestId("ticket-not-found")).toBeTruthy();
    expect(mocks.apiFetch).not.toHaveBeenCalled();
  });

  it("has no axe violations", async () => {
    mocks.apiFetch.mockResolvedValue(live());
    const { container } = show();
    await screen.findByRole("heading", { name: "Spring Meetup" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
