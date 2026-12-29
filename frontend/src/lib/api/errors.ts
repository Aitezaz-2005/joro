import { z } from "zod";

const errorDetailSchema = z.object({
  loc: z.array(z.union([z.string(), z.number()])),
  msg: z.string(),
});

export const errorEnvelopeSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string(),
    request_id: z.string(),
    details: z.array(errorDetailSchema).nullish(),
  }),
});

export type ErrorDetail = z.infer<typeof errorDetailSchema>;
export type ErrorEnvelope = z.infer<typeof errorEnvelopeSchema>;

export type ApiErrorInit = {
  status: number;
  code: string;
  message: string;
  request_id?: string | null;
  details?: ErrorDetail[] | null;
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly request_id: string | null;
  readonly details: ErrorDetail[] | null;
  /** Remembers whether the source envelope carried a `details` key, so the round trip is exact. */
  readonly detailsKey: "absent" | "null" | "array";

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.request_id = init.request_id ?? null;
    this.details = init.details ?? null;
    this.detailsKey =
      init.details === undefined ? "absent" : init.details === null ? "null" : "array";
  }
}

export const GENERIC_EVENT_ERROR_MESSAGE = "Something went wrong. Please try again.";

const EVENT_ERROR_MESSAGES: Record<string, string> = {
  not_found: "We could not find that item.",
  forbidden: "You do not have permission to do that.",
  organization_not_operational: "This organization is not active right now.",
  event_locked: "This event can no longer be edited.",
  event_field_locked:
    "That field cannot be changed now. Registrations exist or the event is published.",
  cost_designation_conflict: "The cost setting conflicts with the existing ticket types.",
  event_incomplete: "Add a location or an online link before publishing.",
  no_ticket_type: "Add at least one active ticket type before publishing.",
  invalid_event_transition: "That action is not available for this event right now.",
  event_not_ended: "The event can be completed only after its end time.",
  ticket_price_invalid: "The ticket price does not match the event cost setting.",
  ticket_type_locked: "Price and capacity can no longer be lowered because people have registered.",
  ticket_type_name_taken: "A ticket type with this name already exists for the event.",
  event_cancelled: "This event has been cancelled.",
  event_not_open: "This event is not open for registration.",
  registration_closed: "Registration for this event is closed.",
  ticket_type_unavailable: "This ticket type is not available right now.",
  already_registered: "You are already registered for this event.",
  event_full: "This event is full.",
  invalid_registration_transition: "That registration cannot be changed.",
  registration_checked_in: "This registration has already been checked in and cannot be cancelled.",
  registration_not_confirmed: "This registration is not confirmed.",
  ticket_not_found: "This ticket is not valid for this event.",
  ticket_already_used: "This ticket has already been used.",
  event_not_open_for_check_in: "Check-in is not open for this event.",
  checkin_already_reversed: "This check-in has already been reversed.",
  invalid_cursor: "The list position is no longer valid. Reload the list.",
  rate_limited: "Too many requests. Wait a moment and try again.",
  service_unavailable: "The service is temporarily unavailable. Please try again.",
  network_error: "Could not reach the server. Check your connection and try again.",
};

/** Plain-text message for an events API error code, with a generic fallback. */
export function eventErrorMessage(code: string | null | undefined): string {
  if (code && Object.prototype.hasOwnProperty.call(EVENT_ERROR_MESSAGES, code)) {
    return EVENT_ERROR_MESSAGES[code] as string;
  }
  return GENERIC_EVENT_ERROR_MESSAGE;
}

/** Returns the envelope when `body` is a valid Error_Envelope, otherwise null. */
export function parseErrorEnvelope(body: unknown): ErrorEnvelope | null {
  const result = errorEnvelopeSchema.safeParse(body);
  return result.success ? result.data : null;
}

export function apiErrorFromEnvelope(status: number, env: ErrorEnvelope): ApiError {
  return new ApiError({
    status,
    code: env.error.code,
    message: env.error.message,
    request_id: env.error.request_id,
    details: env.error.details,
  });
}

export function envelopeFromApiError(err: ApiError): ErrorEnvelope {
  const error: ErrorEnvelope["error"] = {
    code: err.code,
    message: err.message,
    request_id: err.request_id ?? "",
  };
  if (err.detailsKey === "array") error.details = err.details;
  else if (err.detailsKey === "null") error.details = null;
  return { error };
}
