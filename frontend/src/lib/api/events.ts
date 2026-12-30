import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { orgPath } from "../org/paths";
import { apiFetch } from "./client";
import { organizationQueryKey } from "./organizations";

/* ----------------------------- Schemas ----------------------------- */

const isoString = z.string();

export const eventStatusSchema = z.enum([
  "draft",
  "published",
  "cancelled",
  "completed",
  "archived",
]);
export const registrationStateSchema = z.enum([
  "registration_upcoming",
  "registration_open",
  "registration_closed",
]);
export const timingStateSchema = z.enum(["ongoing", "ended"]);
export const eventFormatSchema = z.enum(["physical", "online", "hybrid"]);
export const eventVisibilitySchema = z.enum(["public", "members_only"]);
export const costDesignationSchema = z.enum(["free", "paid"]);
export const registrationStatusSchema = z.enum([
  "pending_payment",
  "confirmed",
  "cancelled",
  "rejected",
]);

export const ticketTypeSchema = z.object({
  id: z.string(),
  name: z.string(),
  price_minor: z.number().int(),
  currency: z.string(),
  capacity: z.number().int().nullish(),
  sales_open_at: isoString.nullish(),
  sales_close_at: isoString.nullish(),
  is_active: z.boolean().optional(),
  is_available: z.boolean(),
});

export const eventSchema = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  format: eventFormatSchema,
  visibility: eventVisibilitySchema,
  cost_designation: costDesignationSchema,
  starts_at: isoString,
  ends_at: isoString,
  registration_opens_at: isoString,
  registration_closes_at: isoString,
  location: z.string().nullish(),
  online_url: z.string().nullish(),
  status: eventStatusSchema,
  registration_state: registrationStateSchema.nullable(),
  timing_state: timingStateSchema.nullable(),
  published_at: isoString.nullish(),
  cancelled_at: isoString.nullish(),
  cancel_reason: z.string().nullish(),
  ticket_types: z.array(ticketTypeSchema),
  my_registration_id: z.string().nullish(),
  registration_counts: z.record(z.string(), z.number()).nullish(),
});

export const registrationSchema = z.object({
  id: z.string(),
  event_id: z.string(),
  ticket_type_id: z.string(),
  ticket_type_name: z.string(),
  status: registrationStatusSchema,
  price_minor_snapshot: z.number().int(),
  currency: z.string(),
  created_at: isoString,
  cancelled_at: isoString.nullish(),
});

/** Carries the one-time ticket token for a confirmed free registration only. */
export const registrationCreatedSchema = registrationSchema.extend({
  ticket_token: z.string().nullish(),
  ticket_version: z.number().int().nullish(),
});

export const ticketIssuedSchema = z.object({
  ticket_token: z.string(),
  ticket_version: z.number().int(),
});

export const participantSchema = z.object({
  registration_id: z.string(),
  display_name: z.string(),
  ticket_type_name: z.string(),
  status: registrationStatusSchema,
  registered_at: isoString,
});

export const attendanceParticipantSchema = participantSchema.extend({
  checked_in_at: isoString.nullish(),
  check_in_id: z.string().nullish(),
  check_in_method: z.enum(["qr", "manual"]).nullish(),
});

export const checkInResultSchema = z.object({
  attendee_display_name: z.string(),
  ticket_type_name: z.string(),
  checked_in_at: isoString,
});

export const checkInReversalSchema = z.object({
  id: z.string(),
  registration_id: z.string().nullish(),
  reversed_at: isoString.nullish(),
});

export const myRegistrationSchema = z.object({
  id: z.string(),
  event_id: z.string(),
  event_title: z.string(),
  starts_at: isoString,
  organization_id: z.string(),
  organization_name: z.string(),
  status: registrationStatusSchema,
  registration_state: registrationStateSchema.nullable(),
  timing_state: timingStateSchema.nullable(),
});

export const publicEventTicketTypeSchema = z.object({
  name: z.string(),
  price_minor: z.number().int(),
  currency: z.string(),
  is_available: z.boolean(),
});

export const publicEventSchema = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  format: eventFormatSchema,
  location: z.string().nullish(),
  starts_at: isoString,
  ends_at: isoString,
  cost_designation: costDesignationSchema,
  registration_state: registrationStateSchema.nullable(),
  timing_state: timingStateSchema.nullable(),
  ticket_types: z.array(publicEventTicketTypeSchema),
});

function pageSchema<T extends z.ZodTypeAny>(item: T) {
  return z.object({ items: z.array(item), next_cursor: z.string().nullable() });
}

export const attendanceSummarySchema = z.object({
  confirmed_count: z.number().int(),
  checked_in_count: z.number().int(),
  not_checked_in_count: z.number().int(),
  items: z.array(attendanceParticipantSchema),
  next_cursor: z.string().nullable(),
});

export type EventStatus = z.infer<typeof eventStatusSchema>;
export type RegistrationState = z.infer<typeof registrationStateSchema>;
export type TimingState = z.infer<typeof timingStateSchema>;
export type EventFormat = z.infer<typeof eventFormatSchema>;
export type EventVisibility = z.infer<typeof eventVisibilitySchema>;
export type CostDesignation = z.infer<typeof costDesignationSchema>;
export type RegistrationStatus = z.infer<typeof registrationStatusSchema>;
export type TicketType = z.infer<typeof ticketTypeSchema>;
export type EventModel = z.infer<typeof eventSchema>;
export type Registration = z.infer<typeof registrationSchema>;
export type RegistrationCreated = z.infer<typeof registrationCreatedSchema>;
export type TicketIssued = z.infer<typeof ticketIssuedSchema>;
export type Participant = z.infer<typeof participantSchema>;
export type AttendanceParticipant = z.infer<typeof attendanceParticipantSchema>;
export type AttendanceSummary = z.infer<typeof attendanceSummarySchema>;
export type CheckInResult = z.infer<typeof checkInResultSchema>;
export type MyRegistration = z.infer<typeof myRegistrationSchema>;
export type PublicEvent = z.infer<typeof publicEventSchema>;
export type CursorPage<T> = { items: T[]; next_cursor: string | null };

/* ----------------------------- Inputs ----------------------------- */

export type EventInput = {
  title: string;
  description?: string;
  format: EventFormat;
  visibility?: EventVisibility;
  cost_designation: CostDesignation;
  starts_at: string;
  ends_at: string;
  registration_opens_at?: string | null;
  registration_closes_at?: string | null;
  location?: string | null;
  online_url?: string | null;
};

export type EventPatch = Partial<EventInput>;

export type TicketTypeInput = {
  name: string;
  price_minor: number;
  capacity: number;
  sales_open_at?: string | null;
  sales_close_at?: string | null;
};

export type TicketTypePatch = Partial<TicketTypeInput> & { is_active?: boolean };

export type EventTransition = "publish" | "cancel" | "complete" | "archive";

export type CursorParams = { limit?: number; cursor?: string };
export type EventsParams = CursorParams & { status?: EventStatus };
export type RegistrationsParams = CursorParams & {
  status?: RegistrationStatus;
  /** Case-insensitive name search. */
  q?: string;
};

/* ----------------------------- Helpers ----------------------------- */

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function request<S extends z.ZodTypeAny>(
  schema: S,
  path: string,
  options: { method?: string; body?: unknown; signal?: AbortSignal } = {},
): Promise<z.infer<S>> {
  return schema.parse(await apiFetch<unknown>(path, options));
}

function eventPath(organizationId: string, eventId: string, suffix = ""): string {
  const base = `events/${encodeURIComponent(eventId)}`;
  return orgPath(organizationId, suffix ? `${base}/${suffix}` : base);
}

/* ----------------------------- Query keys ----------------------------- */

export function eventsQueryKey(organizationId: string, params: EventsParams = {}) {
  return [...organizationQueryKey(organizationId), "events", "list", params] as const;
}

export function eventQueryKey(organizationId: string, eventId: string) {
  return [...organizationQueryKey(organizationId), "events", "detail", eventId] as const;
}

export function eventRegistrationsQueryKey(
  organizationId: string,
  eventId: string,
  params: RegistrationsParams = {},
) {
  return [
    ...organizationQueryKey(organizationId),
    "events",
    "registrations",
    eventId,
    params,
  ] as const;
}

export function eventAttendanceQueryKey(
  organizationId: string,
  eventId: string,
  params: CursorParams = {},
) {
  return [
    ...organizationQueryKey(organizationId),
    "events",
    "attendance",
    eventId,
    params,
  ] as const;
}

export const MY_REGISTRATIONS_QUERY_KEY = ["me", "registrations"] as const;

export function publicEventsQueryKey(slug: string, params: CursorParams = {}) {
  return ["public", "events", slug, "list", params] as const;
}

export function publicEventQueryKey(slug: string, eventId: string) {
  return ["public", "events", slug, "detail", eventId] as const;
}

function invalidateEvents(queryClient: QueryClient, organizationId: string) {
  void queryClient.invalidateQueries({
    queryKey: [...organizationQueryKey(organizationId), "events"],
  });
  void queryClient.invalidateQueries({ queryKey: MY_REGISTRATIONS_QUERY_KEY });
}

/* ----------------------------- Event queries ----------------------------- */

export function useEvents(organizationId: string | undefined, params: EventsParams = {}) {
  return useQuery({
    queryKey: eventsQueryKey(organizationId ?? "", params),
    queryFn: ({ signal }) =>
      request(
        pageSchema(eventSchema),
        `${orgPath(organizationId as string, "events")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId),
  });
}

export function useEvent(organizationId: string | undefined, eventId: string | undefined) {
  return useQuery({
    queryKey: eventQueryKey(organizationId ?? "", eventId ?? ""),
    queryFn: ({ signal }) =>
      request(eventSchema, eventPath(organizationId as string, eventId as string), { signal }),
    enabled: Boolean(organizationId && eventId),
  });
}

/* ----------------------------- Event mutations ----------------------------- */

/** Requires `events.manage`. */
export function useCreateEvent(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: EventInput) =>
      request(eventSchema, orgPath(organizationId, "events"), { method: "POST", body: input }),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/** Requires `events.manage`. At least one field is required. */
export function useUpdateEvent(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: EventPatch) =>
      request(eventSchema, eventPath(organizationId, eventId), { method: "PATCH", body: patch }),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/**
 * `publish` needs `events.publish`. The others need `events.manage`.
 * `reason` (3 to 500 characters) is sent for `cancel` only.
 */
export function useTransitionEvent(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ action, reason }: { action: EventTransition; reason?: string }) =>
      request(eventSchema, eventPath(organizationId, eventId, action), {
        method: "POST",
        body: action === "cancel" ? { reason } : undefined,
      }),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/** Requires `events.manage`. */
export function useCreateTicketType(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: TicketTypeInput) =>
      request(ticketTypeSchema, eventPath(organizationId, eventId, "ticket-types"), {
        method: "POST",
        body: input,
      }),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/** Requires `events.manage`. */
export function useUpdateTicketType(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ ticketTypeId, patch }: { ticketTypeId: string; patch: TicketTypePatch }) =>
      request(
        ticketTypeSchema,
        eventPath(organizationId, eventId, `ticket-types/${encodeURIComponent(ticketTypeId)}`),
        { method: "PATCH", body: patch },
      ),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/* ----------------------------- Registrations ----------------------------- */

/** The response may carry a one-time `ticket_token`. Keep it in component memory only. */
export function useRegisterForEvent(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ticketTypeId: string) =>
      request(registrationCreatedSchema, eventPath(organizationId, eventId, "registrations"), {
        method: "POST",
        body: { ticket_type_id: ticketTypeId },
      }),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/** Requires `registrations.view`. */
export function useEventRegistrations(
  organizationId: string | undefined,
  eventId: string | undefined,
  params: RegistrationsParams = {},
) {
  return useQuery({
    queryKey: eventRegistrationsQueryKey(organizationId ?? "", eventId ?? "", params),
    queryFn: ({ signal }) =>
      request(
        pageSchema(participantSchema),
        `${eventPath(organizationId as string, eventId as string, "registrations")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId && eventId),
  });
}

/** The registrant, or a caller with `events.manage`. */
export function useCancelRegistration(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (registrationId: string) =>
      request(
        registrationSchema,
        orgPath(organizationId, `registrations/${encodeURIComponent(registrationId)}/cancel`),
        { method: "POST" },
      ),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/** Registrant only. Issues or rotates the ticket and returns the token once. No cache write. */
export function useIssueTicket(organizationId: string) {
  return useMutation({
    mutationFn: (registrationId: string) =>
      request(
        ticketIssuedSchema,
        orgPath(organizationId, `registrations/${encodeURIComponent(registrationId)}/ticket`),
        { method: "POST" },
      ),
  });
}

export function useMyRegistrations(params: CursorParams = {}) {
  return useQuery({
    queryKey: [...MY_REGISTRATIONS_QUERY_KEY, params],
    queryFn: ({ signal }) =>
      request(pageSchema(myRegistrationSchema), `/me/registrations${queryString(params)}`, {
        signal,
      }),
  });
}

/* ----------------------------- Attendance ----------------------------- */

/** Requires `attendance.scan`. The token travels in the body only and is never cached. */
export function useScanCheckIn(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (token: string) =>
      request(checkInResultSchema, eventPath(organizationId, eventId, "check-ins"), {
        method: "POST",
        body: { token },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: [...organizationQueryKey(organizationId), "events", "attendance", eventId],
      });
    },
  });
}

/** Requires `attendance.scan`. */
export function useManualCheckIn(organizationId: string, eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (registrationId: string) =>
      request(checkInResultSchema, eventPath(organizationId, eventId, "check-ins/manual"), {
        method: "POST",
        body: { registration_id: registrationId },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: [...organizationQueryKey(organizationId), "events", "attendance", eventId],
      });
    },
  });
}

/** Requires `attendance.view`. */
export function useEventAttendance(
  organizationId: string | undefined,
  eventId: string | undefined,
  params: CursorParams = {},
) {
  return useQuery({
    queryKey: eventAttendanceQueryKey(organizationId ?? "", eventId ?? "", params),
    queryFn: ({ signal }) =>
      request(
        attendanceSummarySchema,
        `${eventPath(organizationId as string, eventId as string, "attendance")}${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(organizationId && eventId),
  });
}

/** Requires `attendance.reverse`. */
export function useReverseCheckIn(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ checkInId, reason }: { checkInId: string; reason: string }) =>
      request(
        checkInReversalSchema,
        orgPath(organizationId, `check-ins/${encodeURIComponent(checkInId)}/reversal`),
        { method: "POST", body: { reason } },
      ),
    onSuccess: () => invalidateEvents(queryClient, organizationId),
  });
}

/* ----------------------------- Public ----------------------------- */

export function usePublicEvents(slug: string | undefined, params: CursorParams = {}) {
  return useQuery({
    queryKey: publicEventsQueryKey(slug ?? "", params),
    queryFn: ({ signal }) =>
      request(
        pageSchema(publicEventSchema),
        `/public/organizations/${encodeURIComponent(slug as string)}/events${queryString(params)}`,
        { signal },
      ),
    enabled: Boolean(slug),
  });
}

export function usePublicEvent(slug: string | undefined, eventId: string | undefined) {
  return useQuery({
    queryKey: publicEventQueryKey(slug ?? "", eventId ?? ""),
    queryFn: ({ signal }) =>
      request(
        publicEventSchema,
        `/public/organizations/${encodeURIComponent(slug as string)}/events/${encodeURIComponent(eventId as string)}`,
        { signal },
      ),
    enabled: Boolean(slug && eventId),
  });
}
