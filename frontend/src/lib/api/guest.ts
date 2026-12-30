import { useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { orgPath } from "../org/paths";
import { apiFetch } from "./client";
import { ApiError } from "./errors";
import { costDesignationSchema, eventFormatSchema, publicEventTicketTypeSchema } from "./events";
import { organizationQueryKey } from "./organizations";

const isoString = z.string().min(1);

/* ------------------------------ Explore events ------------------------------ */

export const publicSearchEventSchema = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  format: eventFormatSchema,
  location: z.string().nullish(),
  starts_at: isoString,
  ends_at: isoString,
  cost_designation: costDesignationSchema,
  registration_state: z.string().nullable(),
  timing_state: z.string().nullable(),
  organization_slug: z.string(),
  organization_name: z.string(),
  category_code: z.string(),
  category_label: z.string(),
  ticket_types: z.array(publicEventTicketTypeSchema),
});
export type PublicSearchEvent = z.infer<typeof publicSearchEventSchema>;

const searchPageSchema = z.object({
  items: z.array(publicSearchEventSchema),
  next_cursor: z.string().nullable(),
});
export type PublicSearchPage = z.infer<typeof searchPageSchema>;

export type PublicSearchParams = { q?: string; category?: string; cursor?: string; limit?: number };

export function publicSearchQueryKey(params: PublicSearchParams) {
  return ["public", "events", "search", params] as const;
}

function searchQuery(params: PublicSearchParams): string {
  const search = new URLSearchParams();
  const q = params.q?.trim();
  if (q) search.set("q", q.slice(0, 100));
  if (params.category) search.set("category", params.category);
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** Published public events of approved organizations, across every organization. */
export async function searchPublicEvents(
  params: PublicSearchParams,
  signal?: AbortSignal,
): Promise<PublicSearchPage> {
  const data = await apiFetch<unknown>(`/public/events${searchQuery(params)}`, { signal });
  return searchPageSchema.parse(data);
}

/** "open", "full" or "closed" for the event card badge. */
export function searchEventStatus(event: PublicSearchEvent): "open" | "full" | "closed" {
  if (event.timing_state === "ended" || event.registration_state !== "registration_open") {
    return "closed";
  }
  return event.ticket_types.some((ticket) => ticket.is_available) ? "open" : "full";
}

/* ------------------------------ Guest registration ------------------------------ */

export const guestRegistrationCreatedSchema = z.object({
  registration_id: z.string(),
  status: z.literal("confirmed"),
  ticket_token: z.string().min(1),
});
export type GuestRegistrationCreated = z.infer<typeof guestRegistrationCreatedSchema>;

/** Name and email only. The server sets the price, status and ticket type. */
export async function registerGuestForEvent(
  slug: string,
  eventId: string,
  input: { name: string; email: string },
): Promise<GuestRegistrationCreated> {
  const data = await apiFetch<unknown>(
    `/public/organizations/${encodeURIComponent(slug)}/events/${encodeURIComponent(eventId)}/registrations`,
    { method: "POST", body: { name: input.name, email: input.email } },
  );
  return guestRegistrationCreatedSchema.parse(data);
}

/** The server answers 204 with no body, which `apiFetch` reports as status 204. */
export async function cancelGuestRegistration(
  registrationId: string,
  token: string,
): Promise<void> {
  try {
    await apiFetch<unknown>(`/public/registrations/${encodeURIComponent(registrationId)}/cancel`, {
      method: "POST",
      body: { token },
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 204) return;
    throw error;
  }
}

/* ------------------------------ Ticket by link ------------------------------ */

export const publicTicketSchema = z.object({
  registration_id: z.string(),
  ticket_token: z.string(),
  status: z.literal("confirmed"),
  event_title: z.string(),
  starts_at: isoString,
  ends_at: isoString,
  format: eventFormatSchema,
  location: z.string().nullish(),
  organization_name: z.string(),
  holder_name: z.string(),
});
export type PublicTicket = z.infer<typeof publicTicketSchema>;

/** The token travels in the request body, never in a URL the API sees. Null means not found. */
export async function lookupTicket(
  token: string,
  signal?: AbortSignal,
): Promise<PublicTicket | null> {
  try {
    const data = await apiFetch<unknown>("/public/tickets/lookup", {
      method: "POST",
      body: { token },
      signal,
    });
    return publicTicketSchema.parse(data);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/* ------------------------------ Dashboard ------------------------------ */

export const dashboardSchema = z.object({
  upcoming_events: z.number().int().min(0),
  registrations_this_week: z.number().int().min(0),
  check_in_rate: z.number().min(0).max(1),
  checked_in_count: z.number().int().min(0),
  confirmed_count: z.number().int().min(0),
});
export type Dashboard = z.infer<typeof dashboardSchema>;

export function dashboardQueryKey(organizationId: string) {
  return [...organizationQueryKey(organizationId), "dashboard"] as const;
}

export function useDashboard(organizationId: string | undefined) {
  return useQuery({
    queryKey: dashboardQueryKey(organizationId ?? ""),
    enabled: Boolean(organizationId),
    retry: false,
    queryFn: async ({ signal }) =>
      dashboardSchema.parse(
        await apiFetch<unknown>(orgPath(organizationId as string, "dashboard"), { signal }),
      ),
  });
}

/** "62%" style text. */
export function formatRate(rate: number): string {
  return `${Math.round(rate * 100)}%`;
}
