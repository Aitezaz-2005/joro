import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { publicEventSchema, type PublicEvent } from "@/lib/api/events";
import { lookupTicket, registerGuestForEvent, type PublicTicket } from "@/lib/api/guest";
import type { ExploreEvent } from "@/lib/events/explore-filter";
import { loadTickets, type DeviceTicket } from "@/lib/tickets/device-tickets";

/** Thrown when a screen needs the demo layer and the demo flag is off. */
export class DemoUnavailableError extends Error {
  constructor() {
    super("This data is not available yet.");
    this.name = "DemoUnavailableError";
  }
}

export function isDemoUnavailable(error: unknown): boolean {
  return error instanceof DemoUnavailableError;
}

/**
 * The only place that imports the demo layer. The condition is a build-time constant, so
 * production builds with the flag off drop the import and the demo chunk.
 */
export async function loadDemo(): Promise<typeof import("@/demo")> {
  if (import.meta.env.VITE_USE_DEMO_DATA === "true") {
    return import("@/demo");
  }
  throw new DemoUnavailableError();
}

/* ------------------------------ Explore ------------------------------ */

export function useExploreEvents() {
  return useQuery({
    queryKey: ["demo", "explore-events"],
    queryFn: async () => (await loadDemo()).listExploreEvents(),
    retry: false,
  });
}

/* ------------------------------ Event page ------------------------------ */

export const PAID_EVENT_MESSAGE =
  "This is a paid event. Payment is arranged with the organizer, so tickets are not issued here.";

export type EventPageModel = {
  id: string;
  slug: string;
  title: string;
  description: string;
  location: string | null;
  startsAt: string;
  endsAt: string;
  organizationName: string | null;
  status: "open" | "full" | "closed";
  /** Why registration is not possible, or null when it is. */
  reason: string | null;
  isDemo: boolean;
};

export function fromPublicEvent(slug: string, event: PublicEvent): EventPageModel {
  let status: EventPageModel["status"] = "open";
  let reason: string | null = null;
  if (event.timing_state === "ended") {
    status = "closed";
    reason = "This event has ended.";
  } else if (event.registration_state === "registration_upcoming") {
    status = "closed";
    reason = "Registration is not open yet.";
  } else if (event.registration_state === "registration_closed") {
    status = "closed";
    reason = "Registration is closed.";
  } else if (!event.ticket_types.some((ticket) => ticket.is_available)) {
    status = "full";
    reason = "This event is full.";
  } else if (event.cost_designation === "paid") {
    // Version 1 is free events only. No ticket is created for a paid event.
    reason = PAID_EVENT_MESSAGE;
  }
  return {
    id: event.id,
    slug,
    title: event.title,
    description: event.description,
    location: event.location ?? null,
    startsAt: event.starts_at,
    endsAt: event.ends_at,
    organizationName: null,
    status,
    reason,
    isDemo: false,
  };
}

export function fromExploreEvent(event: ExploreEvent): EventPageModel {
  return {
    id: event.id,
    slug: event.slug,
    title: event.title,
    description: event.description,
    location: event.location,
    startsAt: event.startsAt,
    endsAt: event.endsAt,
    organizationName: event.organizationName,
    status: event.status,
    reason:
      event.status === "full"
        ? "This event is full."
        : event.status === "closed"
          ? "Registration is closed."
          : null,
    isDemo: true,
  };
}

/** The real public event first. When it fails and the demo flag is on, a demo event with that id. */
export function useEventPage(slug: string | undefined, eventId: string | undefined) {
  return useQuery({
    queryKey: ["event-page", slug ?? "", eventId ?? ""],
    enabled: Boolean(slug && eventId),
    retry: false,
    queryFn: async ({ signal }): Promise<EventPageModel> => {
      const path = `/public/organizations/${encodeURIComponent(slug as string)}/events/${encodeURIComponent(eventId as string)}`;
      try {
        const data = publicEventSchema.parse(await apiFetch<unknown>(path, { signal }));
        return fromPublicEvent(slug as string, data);
      } catch (error) {
        try {
          const found = (await loadDemo()).findExploreEvent(slug as string, eventId as string);
          if (found) return fromExploreEvent(found);
        } catch {
          // Demo unavailable: report the real error.
        }
        throw error;
      }
    },
  });
}

/** Demo events of one organization, used when the real public events list fails. */
export function useOrganizationDemoEvents(slug: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["demo", "organization-events", slug ?? ""],
    enabled: Boolean(slug) && enabled,
    retry: false,
    queryFn: async () => (await loadDemo()).listOrganizationEvents(slug as string),
  });
}

/* ------------------------------ Registration ------------------------------ */

export const guestRegistrationSchema = z.object({
  name: z.string().trim().min(1, "Enter your name.").max(120, "Use 120 characters or fewer."),
  email: z.string().trim().email("Enter a valid email address.").max(254),
});
export type GuestRegistrationInput = z.infer<typeof guestRegistrationSchema>;

/**
 * Registers a guest. A real event goes to the API (name and email only). A demo event
 * (shown only while the demo flag is on) stays in the demo layer.
 */
export async function registerGuest(
  event: EventPageModel,
  input: GuestRegistrationInput,
): Promise<DeviceTicket> {
  if (event.isDemo) {
    return (await loadDemo()).registerGuest({ slug: event.slug, eventId: event.id, ...input });
  }
  const created = await registerGuestForEvent(event.slug, event.id, input);
  return {
    token: created.ticket_token,
    registrationId: created.registration_id,
    eventId: event.id,
    eventTitle: event.title,
    startsAt: event.startsAt,
    holderName: input.name.trim(),
    savedAt: new Date().toISOString(),
  };
}

export type TicketView = {
  ticket: DeviceTicket;
  isDemo: boolean;
  /** Event details from the server, when the server answered. */
  live: PublicTicket | null;
  /** True when the server could not be reached and the copy saved on this device is shown. */
  offline: boolean;
};

/**
 * A ticket by link token. The server first (it knows if the ticket was cancelled). When the
 * server cannot be reached, the copy saved on this device. Then the demo layer when the flag
 * is on. Null means not found.
 */
export async function findTicketByToken(
  token: string,
  signal?: AbortSignal,
): Promise<TicketView | null> {
  const local = loadTickets().find((ticket) => ticket.token === token) ?? null;
  let live: PublicTicket | null = null;
  try {
    live = await lookupTicket(token, signal);
  } catch (error) {
    if (local) return { ticket: local, isDemo: false, live: null, offline: true };
    // Nothing on this device: only a demo ticket can still be shown.
    let demo: DeviceTicket | null = null;
    try {
      demo = (await loadDemo()).findTicket(token);
    } catch {
      demo = null;
    }
    if (demo) return { ticket: demo, isDemo: true, live: null, offline: false };
    throw error instanceof ApiError
      ? error
      : new ApiError({ status: 0, code: "network_error", message: "Network request failed." });
  }
  if (live) {
    return {
      ticket: {
        token,
        registrationId: live.registration_id,
        eventId: local?.eventId ?? live.registration_id,
        eventTitle: live.event_title,
        startsAt: live.starts_at,
        holderName: live.holder_name,
        savedAt: local?.savedAt ?? new Date().toISOString(),
      },
      isDemo: false,
      live,
      offline: false,
    };
  }
  try {
    const found = (await loadDemo()).findTicket(token);
    return found ? { ticket: found, isDemo: true, live: null, offline: false } : null;
  } catch (error) {
    if (isDemoUnavailable(error)) return null;
    throw error;
  }
}

/* ------------------------------ Dashboard and team ------------------------------ */

export function useDashboardNumbers() {
  return useQuery({
    queryKey: ["demo", "dashboard"],
    queryFn: async () => (await loadDemo()).dashboardNumbers(),
    retry: false,
  });
}

export function useTeam() {
  return useQuery({
    queryKey: ["demo", "team"],
    queryFn: async () => (await loadDemo()).listTeam(),
    retry: false,
  });
}

export async function inviteTeamMember(
  email: string,
  role: "owner" | "manager" | "check_in_staff",
) {
  return (await loadDemo()).inviteMember(email, role);
}
