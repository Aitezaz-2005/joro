import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { configureApiFetch } from "./client";
import { GENERIC_EVENT_ERROR_MESSAGE, eventErrorMessage } from "./errors";
import {
  attendanceSummarySchema,
  checkInResultSchema,
  eventSchema,
  publicEventSchema,
  registrationCreatedSchema,
  ticketIssuedSchema,
  useEvent,
  useRegisterForEvent,
} from "./events";

const BASE = "http://api.test/api/v1";

const ticketType = {
  id: "t1",
  name: "General",
  price_minor: 0,
  currency: "PKR",
  capacity: 10,
  is_available: true,
};

const validEvent = {
  id: "e1",
  title: "Open day",
  description: "Hello",
  format: "physical",
  visibility: "public",
  cost_designation: "free",
  starts_at: "2030-01-01T10:00:00Z",
  ends_at: "2030-01-01T12:00:00Z",
  registration_opens_at: "2029-12-01T10:00:00Z",
  registration_closes_at: "2030-01-01T09:00:00Z",
  location: "Hall",
  status: "published",
  registration_state: "registration_open",
  timing_state: null,
  ticket_types: [ticketType],
};

const validRegistration = {
  id: "r1",
  event_id: "e1",
  ticket_type_id: "t1",
  ticket_type_name: "General",
  status: "confirmed",
  price_minor_snapshot: 0,
  currency: "PKR",
  created_at: "2030-01-01T00:00:00Z",
};

describe("events response schemas", () => {
  it("accepts a valid event and rejects an unknown status", () => {
    expect(eventSchema.safeParse(validEvent).success).toBe(true);
    expect(eventSchema.safeParse({ ...validEvent, status: "bogus" }).success).toBe(false);
  });

  it("rejects an event missing a required field or with a non-integer price", () => {
    const noTitle: Record<string, unknown> = { ...validEvent };
    delete noTitle.title;
    expect(eventSchema.safeParse(noTitle).success).toBe(false);
    expect(
      eventSchema.safeParse({
        ...validEvent,
        ticket_types: [{ ...ticketType, price_minor: 10.5 }],
      }).success,
    ).toBe(false);
  });

  it("accepts a registration with and without a one-time token", () => {
    expect(registrationCreatedSchema.safeParse(validRegistration).success).toBe(true);
    expect(
      registrationCreatedSchema.safeParse({
        ...validRegistration,
        ticket_token: "abc",
        ticket_version: 1,
      }).success,
    ).toBe(true);
    expect(
      registrationCreatedSchema.safeParse({ ...validRegistration, status: "paid" }).success,
    ).toBe(false);
  });

  it("requires a token and version on an issued ticket", () => {
    expect(ticketIssuedSchema.safeParse({ ticket_token: "a", ticket_version: 2 }).success).toBe(
      true,
    );
    expect(ticketIssuedSchema.safeParse({ ticket_token: "a" }).success).toBe(false);
  });

  it("validates check-in and attendance summary shapes", () => {
    expect(
      checkInResultSchema.safeParse({
        attendee_display_name: "Ayesha",
        ticket_type_name: "General",
        checked_in_at: "2030-01-01T10:05:00Z",
      }).success,
    ).toBe(true);
    expect(checkInResultSchema.safeParse({ attendee_display_name: "Ayesha" }).success).toBe(false);
    expect(
      attendanceSummarySchema.safeParse({
        confirmed_count: 1,
        checked_in_count: 0,
        not_checked_in_count: 1,
        items: [],
        next_cursor: null,
      }).success,
    ).toBe(true);
    expect(attendanceSummarySchema.safeParse({ items: [], next_cursor: null }).success).toBe(false);
  });

  it("validates a public event", () => {
    const publicEvent = {
      id: "e1",
      title: "Open day",
      description: "",
      format: "online",
      starts_at: "2030-01-01T10:00:00Z",
      ends_at: "2030-01-01T12:00:00Z",
      cost_designation: "paid",
      registration_state: null,
      timing_state: "ended",
      ticket_types: [{ name: "VIP", price_minor: 50000, currency: "PKR", is_available: false }],
    };
    expect(publicEventSchema.safeParse(publicEvent).success).toBe(true);
    expect(publicEventSchema.safeParse({ ...publicEvent, ticket_types: [{}] }).success).toBe(false);
  });
});

describe("eventErrorMessage", () => {
  const codes = [
    "not_found",
    "forbidden",
    "organization_not_operational",
    "event_locked",
    "event_field_locked",
    "cost_designation_conflict",
    "event_incomplete",
    "no_ticket_type",
    "invalid_event_transition",
    "event_not_ended",
    "ticket_price_invalid",
    "ticket_type_locked",
    "ticket_type_name_taken",
    "event_cancelled",
    "event_not_open",
    "registration_closed",
    "ticket_type_unavailable",
    "already_registered",
    "event_full",
    "invalid_registration_transition",
    "registration_checked_in",
    "registration_not_confirmed",
    "ticket_not_found",
    "ticket_already_used",
    "event_not_open_for_check_in",
    "checkin_already_reversed",
    "invalid_cursor",
    "rate_limited",
    "service_unavailable",
    "network_error",
  ];

  it.each(codes)("has a specific message for %s", (code) => {
    const message = eventErrorMessage(code);
    expect(message.length).toBeGreaterThan(0);
    expect(message).not.toBe(GENERIC_EVENT_ERROR_MESSAGE);
  });

  it("uses distinct messages for the registration rejection codes", () => {
    const set = new Set(
      ["event_full", "already_registered", "registration_closed", "event_cancelled"].map(
        eventErrorMessage,
      ),
    );
    expect(set.size).toBe(4);
  });

  it("falls back to the generic message for unknown, empty, or inherited keys", () => {
    for (const code of ["unknown_code", "", null, undefined, "constructor", "toString"]) {
      expect(eventErrorMessage(code)).toBe(GENERIC_EVENT_ERROR_MESSAGE);
    }
  });
});

describe("events hooks", () => {
  const fetchFn = vi.fn();

  function wrapper() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    function Wrapper({ children }: { children: ReactNode }) {
      return createElement(QueryClientProvider, { client }, children);
    }
    return Wrapper;
  }

  function json(body: unknown, status = 200) {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }

  beforeEach(() => {
    fetchFn.mockReset();
    configureApiFetch({
      apiBase: async () => BASE,
      getToken: async () => "tok",
      refresh: vi.fn(),
      signOut: vi.fn().mockResolvedValue(undefined),
      fetch: fetchFn as unknown as typeof fetch,
    });
  });

  afterEach(() => {
    configureApiFetch();
  });

  it("parses a valid event response", async () => {
    fetchFn.mockResolvedValue(json(validEvent));
    const { result } = renderHook(() => useEvent("org1", "e1"), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(fetchFn.mock.calls[0]?.[0]).toBe(`${BASE}/organizations/org1/events/e1`);
    expect(result.current.data?.title).toBe("Open day");
  });

  it("fails the query when the response does not match the schema", async () => {
    fetchFn.mockResolvedValue(json({ ...validEvent, status: "bogus" }));
    const { result } = renderHook(() => useEvent("org1", "e1"), { wrapper: wrapper() });
    await waitFor(() => expect(result.current.isError).toBe(true));
  });

  it("surfaces the error code from an error envelope", async () => {
    fetchFn.mockResolvedValue(
      json({ error: { code: "event_full", message: "full", request_id: "r" } }, 409),
    );
    const { result } = renderHook(() => useRegisterForEvent("org1", "e1"), {
      wrapper: wrapper(),
    });
    result.current.mutate("t1");
    await waitFor(() => expect(result.current.isError).toBe(true));
    const err = result.current.error as unknown as { code: string };
    expect(err.code).toBe("event_full");
    expect(eventErrorMessage(err.code)).toBe("This event is full.");
  });

  it("posts only the ticket type ID when registering", async () => {
    fetchFn.mockResolvedValue(json(validRegistration, 201));
    const { result } = renderHook(() => useRegisterForEvent("org1", "e1"), {
      wrapper: wrapper(),
    });
    result.current.mutate("t1");
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const init = fetchFn.mock.calls[0]?.[1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ ticket_type_id: "t1" });
  });
});
