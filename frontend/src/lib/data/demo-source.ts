import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { apiFetch } from "@/lib/api/client";
import { publicEventSchema, type PublicEvent } from "@/lib/api/events";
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

export async function registerGuest(
  slug: string,
  eventId: string,
  input: GuestRegistrationInput,
): Promise<DeviceTicket> {
  return (await loadDemo()).registerGuest({ slug, eventId, ...input });
}

/** A ticket by link token: this device first, then the demo layer. Null means not found. */
export async function findTicketByToken(
  token: string,
): Promise<{ ticket: DeviceTicket; isDemo: boolean } | null> {
  const local = loadTickets().find((ticket) => ticket.token === token);
  if (local) return { ticket: local, isDemo: false };
  try {
    const found = (await loadDemo()).findTicket(token);
    return found ? { ticket: found, isDemo: true } : null;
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
