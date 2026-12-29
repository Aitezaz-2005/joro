import type { DeviceTicket } from "@/lib/tickets/device-tickets";
import { findExploreEvent } from "./events";

/** 32 random bytes as base64url (43 characters). Holds no personal data. */
export function generateTicketToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// In-memory only. Real ticket lookups belong to the backend.
const issued = new Map<string, DeviceTicket>();

export type GuestRegistration = { slug: string; eventId: string; name: string; email: string };

export class DemoRegistrationError extends Error {}

/** Registers a guest for a demo event. The email is never stored. */
export function registerGuest(input: GuestRegistration): DeviceTicket {
  const event = findExploreEvent(input.slug, input.eventId);
  if (!event) throw new DemoRegistrationError("Event not found.");
  if (event.status !== "open") throw new DemoRegistrationError("Registration is not open.");
  const ticket: DeviceTicket = {
    token: generateTicketToken(),
    eventId: event.id,
    eventTitle: event.title,
    startsAt: event.startsAt,
    holderName: input.name,
    savedAt: new Date().toISOString(),
  };
  issued.set(ticket.token, ticket);
  return { ...ticket };
}

export function findTicket(token: string): DeviceTicket | null {
  return issued.get(token) ?? null;
}
