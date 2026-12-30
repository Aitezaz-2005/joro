import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { axe } from "vitest-axe";
import { loadTickets, saveTicket } from "@/lib/tickets/device-tickets";
import { renderRoute } from "@/test/render-route";
import { MyTicketsRoute } from "./my-tickets";

function ticket(token: string, title: string) {
  return {
    token,
    eventId: `e-${token}`,
    eventTitle: title,
    startsAt: "2030-05-01T10:00:00Z",
    holderName: "Ayesha Noor",
    savedAt: "2030-04-01T00:00:00Z",
  };
}

function show() {
  return renderRoute(<MyTicketsRoute />, { path: "/my-tickets", url: "/my-tickets" });
}

describe("my tickets", () => {
  beforeEach(() => window.localStorage.clear());

  it("shows an empty state when this device holds no tickets", () => {
    show();
    expect(screen.getByTestId("my-tickets-empty")).toBeTruthy();
  });

  it("lists only the tickets saved on this device", () => {
    saveTicket(ticket("t1", "Spring Meetup"));
    saveTicket(ticket("t2", "Robot Build Night"));
    show();
    const list = screen.getByTestId("my-tickets-list");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(
      within(list)
        .getByRole("link", { name: /Show ticket for Spring Meetup/ })
        .getAttribute("href"),
    ).toBe("/tickets#t1"); // the token sits in the fragment, never sent to the web host
  });

  it("removes one ticket from this device and keeps the others", () => {
    saveTicket(ticket("t1", "Spring Meetup"));
    saveTicket(ticket("t2", "Robot Build Night"));
    show();
    fireEvent.click(screen.getByRole("button", { name: /Remove Spring Meetup/ }));
    expect(screen.queryByText("Spring Meetup")).toBeNull();
    expect(screen.getByText("Robot Build Night")).toBeTruthy();
    expect(loadTickets().map((item) => item.token)).toEqual(["t2"]);
  });

  it("has no axe violations", async () => {
    saveTicket(ticket("t1", "Spring Meetup"));
    const { container } = show();
    expect((await axe(container)).violations).toEqual([]);
  });
});
