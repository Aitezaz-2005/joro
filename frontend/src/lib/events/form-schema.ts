import { z } from "zod";

import type {
  CostDesignation,
  EventInput,
  EventModel,
  EventPatch,
  TicketType,
  TicketTypeInput,
  TicketTypePatch,
} from "@/lib/api/events";

import { minorToPkrInput, parsePkrToMinor } from "./money";
import { localInputToUtcIso, utcIsoToLocalInput } from "./time";

/** Mirrors the limits in `backend/app/events/schemas.py`. */
export const TITLE_MIN = 3;
export const TITLE_MAX = 120;
export const DESCRIPTION_MAX = 5000;
export const LOCATION_MAX = 200;
export const ONLINE_URL_MAX = 2048;
export const TICKET_NAME_MIN = 2;
export const TICKET_NAME_MAX = 60;
export const MAX_PRICE_MINOR = 10_000_000_00;
export const MAX_CAPACITY = 100_000;

const len = (value: string) => Array.from(value).length;

export const ticketRowSchema = z.object({
  /** Present for a ticket type that already exists on the server. */
  id: z.string(),
  name: z.string(),
  price: z.string(),
  capacity: z.string(),
  sales_open_at: z.string(),
  sales_close_at: z.string(),
});

export const eventFormSchema = z
  .object({
    title: z.string(),
    format: z.enum(["physical", "online", "hybrid"]),
    starts_at: z.string(),
    ends_at: z.string(),
    location: z.string(),
    online_url: z.string(),
    cost_designation: z.enum(["free", "paid"]),
    ticket_types: z.array(ticketRowSchema),
    registration_opens_at: z.string(),
    registration_closes_at: z.string(),
    visibility: z.enum(["public", "members_only"]),
    description: z.string(),
  })
  .superRefine((value, ctx) => {
    const add = (path: (string | number)[], message: string) =>
      ctx.addIssue({ code: "custom", path, message });

    const title = value.title.trim();
    if (len(title) < TITLE_MIN || len(title) > TITLE_MAX) {
      add(["title"], `Use ${TITLE_MIN} to ${TITLE_MAX} characters.`);
    }
    if (len(value.description) > DESCRIPTION_MAX) {
      add(["description"], `Use at most ${DESCRIPTION_MAX} characters.`);
    }

    const starts = parseLocal(value.starts_at, "starts_at", add, true);
    const ends = parseLocal(value.ends_at, "ends_at", add, true);
    if (starts !== null && ends !== null && ends <= starts) {
      add(["ends_at"], "End must be after the start.");
    }
    const opens = parseLocal(value.registration_opens_at, "registration_opens_at", add, false);
    const closes = parseLocal(value.registration_closes_at, "registration_closes_at", add, false);
    if (opens !== null && closes !== null && closes <= opens) {
      add(["registration_closes_at"], "Registration must close after it opens.");
    }
    if (closes !== null && ends !== null && closes > ends) {
      add(["registration_closes_at"], "Registration cannot close after the event ends.");
    }

    const location = value.location.trim();
    if (len(location) > LOCATION_MAX) {
      add(["location"], `Use at most ${LOCATION_MAX} characters.`);
    }
    const url = value.online_url.trim();
    if (url !== "") {
      if (url.length > ONLINE_URL_MAX) {
        add(["online_url"], "The link is too long.");
      } else if (!isHttpsUrl(url)) {
        add(["online_url"], "Enter a link that starts with https://.");
      }
    }

    const seen = new Set<string>();
    value.ticket_types.forEach((row, index) => {
      const name = row.name.trim();
      if (len(name) < TICKET_NAME_MIN || len(name) > TICKET_NAME_MAX) {
        add(
          ["ticket_types", index, "name"],
          `Use ${TICKET_NAME_MIN} to ${TICKET_NAME_MAX} characters.`,
        );
      } else if (seen.has(name.toLowerCase())) {
        add(["ticket_types", index, "name"], "Ticket type names must be different.");
      }
      seen.add(name.toLowerCase());

      const capacity = Number(row.capacity.trim());
      if (
        row.capacity.trim() === "" ||
        !Number.isInteger(capacity) ||
        capacity < 1 ||
        capacity > MAX_CAPACITY
      ) {
        add(["ticket_types", index, "capacity"], `Enter a whole number from 1 to ${MAX_CAPACITY}.`);
      }

      if (value.cost_designation === "paid") {
        const minor = parsePkrToMinor(row.price);
        if (minor === null || minor <= 0 || minor > MAX_PRICE_MINOR) {
          add(
            ["ticket_types", index, "price"],
            "Enter an amount above 0 in PKR, with up to two decimals.",
          );
        }
      }

      const open = parseLocal(row.sales_open_at, `ticket_types.${index}.sales_open_at`, add, false);
      const close = parseLocal(
        row.sales_close_at,
        `ticket_types.${index}.sales_close_at`,
        add,
        false,
      );
      if (open !== null && close !== null && close <= open) {
        add(["ticket_types", index, "sales_close_at"], "Sales must close after they open.");
      }
    });
  });

export type EventFormValues = z.infer<typeof eventFormSchema>;
export type TicketRowValues = z.infer<typeof ticketRowSchema>;

function isHttpsUrl(text: string): boolean {
  try {
    return new URL(text).protocol === "https:";
  } catch {
    return false;
  }
}

/** Returns epoch ms for a valid value, null for an empty optional value, and reports bad input. */
function parseLocal(
  text: string,
  field: string,
  add: (path: (string | number)[], message: string) => void,
  required: boolean,
): number | null {
  if (text.trim() === "") {
    if (required) add(field.split("."), "Enter a date and time.");
    return null;
  }
  const iso = localInputToUtcIso(text);
  if (iso === null) {
    add(
      field.split(".").map((p) => (/^\d+$/.test(p) ? Number(p) : p)),
      "Enter a valid date and time.",
    );
    return null;
  }
  return Date.parse(iso);
}

/* ----------------------------- Defaults ----------------------------- */

export function emptyTicketRow(): TicketRowValues {
  return { id: "", name: "", price: "", capacity: "", sales_open_at: "", sales_close_at: "" };
}

export function defaultEventFormValues(): EventFormValues {
  return {
    title: "",
    format: "physical",
    starts_at: "",
    ends_at: "",
    location: "",
    online_url: "",
    cost_designation: "free",
    ticket_types: [],
    registration_opens_at: "",
    registration_closes_at: "",
    visibility: "public",
    description: "",
  };
}

function ticketToRow(ticket: TicketType): TicketRowValues {
  return {
    id: ticket.id,
    name: ticket.name,
    price: ticket.price_minor > 0 ? minorToPkrInput(ticket.price_minor) : "",
    capacity: ticket.capacity == null ? "" : String(ticket.capacity),
    sales_open_at: ticket.sales_open_at ? utcIsoToLocalInput(ticket.sales_open_at) : "",
    sales_close_at: ticket.sales_close_at ? utcIsoToLocalInput(ticket.sales_close_at) : "",
  };
}

export function eventToFormValues(event: EventModel): EventFormValues {
  return {
    title: event.title,
    format: event.format,
    starts_at: utcIsoToLocalInput(event.starts_at),
    ends_at: utcIsoToLocalInput(event.ends_at),
    location: event.location ?? "",
    online_url: event.online_url ?? "",
    cost_designation: event.cost_designation,
    ticket_types: event.ticket_types.filter((t) => t.is_active !== false).map(ticketToRow),
    registration_opens_at: utcIsoToLocalInput(event.registration_opens_at),
    registration_closes_at: utcIsoToLocalInput(event.registration_closes_at),
    visibility: event.visibility,
    description: event.description,
  };
}

/* ----------------------------- Payloads ----------------------------- */

function utc(text: string): string | null {
  return text.trim() === "" ? null : localInputToUtcIso(text);
}

/** Body for creating an event. Empty optional fields are left out so the server defaults apply. */
export function buildEventInput(values: EventFormValues): EventInput {
  const input: EventInput = {
    title: values.title.trim(),
    format: values.format,
    visibility: values.visibility,
    cost_designation: values.cost_designation,
    starts_at: utc(values.starts_at) as string,
    ends_at: utc(values.ends_at) as string,
  };
  if (values.description !== "") input.description = values.description;
  const opens = utc(values.registration_opens_at);
  const closes = utc(values.registration_closes_at);
  if (opens) input.registration_opens_at = opens;
  if (closes) input.registration_closes_at = closes;
  if (values.location.trim() !== "") input.location = values.location.trim();
  if (values.online_url.trim() !== "") input.online_url = values.online_url.trim();
  return input;
}

/** Only fields that differ from the saved event, so locked fields are not sent unchanged. */
export function buildEventPatch(values: EventFormValues, original: EventModel): EventPatch {
  const next = buildEventInput(values);
  const patch: EventPatch = {};
  if (next.title !== original.title) patch.title = next.title;
  if ((next.description ?? "") !== original.description) patch.description = next.description ?? "";
  if (next.format !== original.format) patch.format = next.format;
  if (next.visibility !== original.visibility) patch.visibility = next.visibility;
  if (next.cost_designation !== original.cost_designation) {
    patch.cost_designation = next.cost_designation;
  }
  if (!sameInstant(next.starts_at, original.starts_at)) patch.starts_at = next.starts_at;
  if (!sameInstant(next.ends_at, original.ends_at)) patch.ends_at = next.ends_at;
  if (
    next.registration_opens_at &&
    !sameInstant(next.registration_opens_at, original.registration_opens_at)
  ) {
    patch.registration_opens_at = next.registration_opens_at;
  }
  if (
    next.registration_closes_at &&
    !sameInstant(next.registration_closes_at, original.registration_closes_at)
  ) {
    patch.registration_closes_at = next.registration_closes_at;
  }
  if ((next.location ?? null) !== (original.location ?? null))
    patch.location = next.location ?? null;
  if ((next.online_url ?? null) !== (original.online_url ?? null)) {
    patch.online_url = next.online_url ?? null;
  }
  return patch;
}

function sameInstant(a: string, b: string): boolean {
  return Date.parse(a) === Date.parse(b);
}

function rowPriceMinor(row: TicketRowValues, cost: CostDesignation): number {
  return cost === "free" ? 0 : (parsePkrToMinor(row.price) as number);
}

export function buildTicketInput(row: TicketRowValues, cost: CostDesignation): TicketTypeInput {
  const input: TicketTypeInput = {
    name: row.name.trim(),
    price_minor: rowPriceMinor(row, cost),
    capacity: Number(row.capacity.trim()),
  };
  const open = utc(row.sales_open_at);
  const close = utc(row.sales_close_at);
  if (open) input.sales_open_at = open;
  if (close) input.sales_close_at = close;
  return input;
}

/** Changed fields of a saved ticket type. Windows cannot be cleared through the API. */
export function buildTicketPatch(
  row: TicketRowValues,
  original: TicketType,
  cost: CostDesignation,
): TicketTypePatch {
  const next = buildTicketInput(row, cost);
  const patch: TicketTypePatch = {};
  if (next.name !== original.name) patch.name = next.name;
  if (next.price_minor !== original.price_minor) patch.price_minor = next.price_minor;
  if (next.capacity !== original.capacity) patch.capacity = next.capacity;
  if (next.sales_open_at && !sameInstant(next.sales_open_at, original.sales_open_at ?? "")) {
    patch.sales_open_at = next.sales_open_at;
  }
  if (next.sales_close_at && !sameInstant(next.sales_close_at, original.sales_close_at ?? "")) {
    patch.sales_close_at = next.sales_close_at;
  }
  return patch;
}

/* ----------------------------- Errors ----------------------------- */

const ERROR_MESSAGES: Record<string, string> = {
  event_locked: "This event can no longer be edited.",
  event_field_locked:
    "That change is not allowed once the event is published or has registrations. Times can only be widened.",
  cost_designation_conflict: "Change the ticket prices to match the cost before changing it.",
  ticket_price_invalid: "A free event needs a price of 0. A paid event needs a price above 0.",
  ticket_type_locked:
    "Price and currency cannot change after someone registers, and capacity cannot drop below the registered count.",
  ticket_type_name_taken: "Another ticket type in this event already uses that name.",
  forbidden: "You do not have permission to manage events.",
  not_found: "This event was not found.",
  service_unavailable: "The service is unavailable. Try again shortly.",
};

export function eventFormErrorMessage(code: string | null | undefined): string {
  return (
    (code && ERROR_MESSAGES[code]) || "Could not save the event. Check the values and try again."
  );
}
