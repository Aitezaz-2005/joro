import { z } from "zod";

export const ticketSchema = z.object({
  token: z.string().min(1),
  /** Needed to cancel through the ticket link. Older saved tickets do not have it. */
  registrationId: z.string().min(1).optional(),
  eventId: z.string().min(1),
  eventTitle: z.string(),
  startsAt: z.string(),
  holderName: z.string(),
  savedAt: z.string(),
});

export type DeviceTicket = z.infer<typeof ticketSchema>;

export const TICKETS_STORAGE_KEY = "joro.device-tickets.v1";

export const TICKET_STORAGE_FAILED_MESSAGE =
  "Your ticket could not be saved on this device. Keep the ticket link to open it again.";

/** Valid tickets stored on this device. Invalid entries and unreadable storage give no tickets. */
export function loadTickets(): DeviceTicket[] {
  let raw: string | null;
  try {
    raw = window.localStorage.getItem(TICKETS_STORAGE_KEY);
  } catch {
    return [];
  }
  if (raw === null) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const seen = new Set<string>();
  const tickets: DeviceTicket[] = [];
  for (const item of parsed) {
    const result = ticketSchema.safeParse(item);
    if (result.success && !seen.has(result.data.token)) {
      seen.add(result.data.token);
      tickets.push(result.data);
    }
  }
  return tickets;
}

function write(tickets: DeviceTicket[]): boolean {
  try {
    window.localStorage.setItem(TICKETS_STORAGE_KEY, JSON.stringify(tickets));
    return true;
  } catch {
    return false;
  }
}

/** Adds a ticket, replacing one with the same token. Returns false when storage failed. */
export function saveTicket(ticket: DeviceTicket): boolean {
  const parsed = ticketSchema.safeParse(ticket);
  if (!parsed.success) return false;
  const others = loadTickets().filter((item) => item.token !== parsed.data.token);
  return write([...others, parsed.data]);
}

/**
 * The private ticket link. The token sits in the URL fragment, which browsers never send to
 * the web host, so host access logs never record it.
 */
export function ticketLink(token: string): string {
  return `/tickets#${encodeURIComponent(token)}`;
}

/** Removes the ticket with this token and leaves every other ticket as it was. */
export function removeTicket(token: string): boolean {
  return write(loadTickets().filter((item) => item.token !== token));
}
