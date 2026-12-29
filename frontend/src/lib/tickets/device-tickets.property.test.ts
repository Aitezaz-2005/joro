import * as fc from "fast-check";
import { beforeEach, describe, expect, it } from "vitest";
import { loadTickets, removeTicket, saveTicket, type DeviceTicket } from "./device-tickets";

const ticketArb: fc.Arbitrary<DeviceTicket> = fc.record({
  token: fc.stringMatching(/^[A-Za-z0-9_-]{43}$/),
  eventId: fc.uuid(),
  eventTitle: fc.string({ maxLength: 30 }),
  startsAt: fc.constant("2030-01-01T10:00:00.000Z"),
  holderName: fc.string({ minLength: 1, maxLength: 30 }),
  savedAt: fc.constant("2030-01-01T09:00:00.000Z"),
});

const uniqueTickets = fc.uniqueArray(ticketArb, {
  selector: (ticket) => ticket.token,
  maxLength: 8,
});

function sortByToken(tickets: DeviceTicket[]) {
  return [...tickets].sort((a, b) => a.token.localeCompare(b.token));
}

describe("device tickets", () => {
  beforeEach(() => window.localStorage.clear());

  // Feature: 08-frontend-first, Property 2: Device ticket round trip
  // Validates: Requirements 3.3, 3.4
  it("loads exactly the tickets saved, without duplicates", () => {
    fc.assert(
      fc.property(uniqueTickets, (tickets) => {
        window.localStorage.clear();
        for (const ticket of tickets) expect(saveTicket(ticket)).toBe(true);
        for (const ticket of tickets) saveTicket(ticket);
        return JSON.stringify(sortByToken(loadTickets())) === JSON.stringify(sortByToken(tickets));
      }),
      { numRuns: 100 },
    );
  });

  // Feature: 08-frontend-first, Property 3: Removal affects only the removed ticket
  // Validates: Requirements 3.5
  it("removes only the chosen ticket", () => {
    fc.assert(
      fc.property(
        uniqueTickets.filter((tickets) => tickets.length > 0),
        fc.nat(),
        (tickets, pick) => {
          window.localStorage.clear();
          for (const ticket of tickets) saveTicket(ticket);
          const removed = tickets[pick % tickets.length] as DeviceTicket;
          removeTicket(removed.token);
          const rest = tickets.filter((ticket) => ticket.token !== removed.token);
          return JSON.stringify(sortByToken(loadTickets())) === JSON.stringify(sortByToken(rest));
        },
      ),
      { numRuns: 100 },
    );
  });

  it("drops invalid entries and reports storage failure", () => {
    window.localStorage.setItem("joro.device-tickets.v1", JSON.stringify([{ token: 1 }, "x"]));
    expect(loadTickets()).toEqual([]);
    window.localStorage.setItem("joro.device-tickets.v1", "not json");
    expect(loadTickets()).toEqual([]);
  });
});
