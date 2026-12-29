import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { saveTicket } from "@/lib/tickets/device-tickets";
import { renderRoute } from "@/test/render-route";

vi.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value, title }: { value: string; title?: string }) => (
    <svg role="img" aria-label={title ?? "QR"} data-value={value} />
  ),
}));

import { TicketPageRoute } from "./ticket-page";

const TOKEN = "A".repeat(43);

function show(token = TOKEN) {
  return renderRoute(<TicketPageRoute />, { path: "/tickets/:token", url: `/tickets/${token}` });
}

describe("ticket page", () => {
  beforeEach(() => window.localStorage.clear());

  it("shows loading, then the ticket QR code from the token only", async () => {
    saveTicket({
      token: TOKEN,
      eventId: "e1",
      eventTitle: "Spring Meetup",
      startsAt: "2030-05-01T10:00:00Z",
      holderName: "Ayesha Noor",
      savedAt: "2030-04-01T00:00:00Z",
    });
    show();
    expect(screen.getByText("Loading your ticket...")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Spring Meetup" })).toBeTruthy();
    const qr = screen.getByRole("img", { name: "QR ticket for Spring Meetup" });
    expect(qr.getAttribute("data-value")).toBe(TOKEN);
    expect(screen.getByText("Ayesha Noor")).toBeTruthy();
  });

  it("shows a not-found state for an unknown ticket link", async () => {
    show("unknown-token");
    expect(await screen.findByTestId("ticket-not-found")).toBeTruthy();
    const empty = screen.getByTestId("ticket-not-found");
    expect(within(empty).getByRole("link", { name: "My tickets" })).toBeTruthy();
  });

  it("has no axe violations", async () => {
    saveTicket({
      token: TOKEN,
      eventId: "e1",
      eventTitle: "Spring Meetup",
      startsAt: "2030-05-01T10:00:00Z",
      holderName: "Ayesha Noor",
      savedAt: "2030-04-01T00:00:00Z",
    });
    const { container } = show();
    await screen.findByRole("heading", { name: "Spring Meetup" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
