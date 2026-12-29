import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { EventModel } from "@/lib/api/events";
import { ApiError } from "@/lib/api/errors";
import { buildEventInput, defaultEventFormValues } from "@/lib/events/form-schema";
import { localInputToUtcIso } from "@/lib/events/time";

import { EventFormRoute } from "./event-form";

const mocks = vi.hoisted(() => ({
  createEvent: vi.fn(),
  updateEvent: vi.fn(),
  createTicket: vi.fn(),
  updateTicket: vi.fn(),
  event: { current: undefined as unknown },
}));

vi.mock("@/lib/api/events", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api/events")>();
  const mutation = (fn: (...args: unknown[]) => unknown) => () => ({
    mutateAsync: fn,
    isPending: false,
  });
  return {
    ...original,
    useCreateEvent: mutation(mocks.createEvent),
    useUpdateEvent: mutation(mocks.updateEvent),
    useCreateTicketType: mutation(mocks.createTicket),
    useUpdateTicketType: mutation(mocks.updateTicket),
    useEvent: () => ({
      isPending: false,
      isError: false,
      data: mocks.event.current,
      refetch: vi.fn(),
    }),
  };
});

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api/permissions")>();
  return {
    ...original,
    useMyAccess: () => ({
      isPending: false,
      isError: false,
      data: { membership_id: "m1", is_owner: false, permissions: ["events.manage"] },
      refetch: vi.fn(),
    }),
  };
});

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const EVENT_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";

const FORBIDDEN_FIELDS = [
  "id",
  "organization_id",
  "status",
  "created_by",
  "published_at",
  "cancelled_at",
  "registration_state",
  "timing_state",
  "ticket_types",
  "price_minor",
  "payment_status",
];

function savedEvent(overrides: Partial<EventModel> = {}): EventModel {
  return {
    id: EVENT_ID,
    title: "Annual Gala",
    description: "",
    format: "physical",
    visibility: "public",
    cost_designation: "paid",
    starts_at: "2030-03-01T10:00:00.000Z",
    ends_at: "2030-03-01T14:00:00.000Z",
    registration_opens_at: "2030-01-01T10:00:00.000Z",
    registration_closes_at: "2030-03-01T09:00:00.000Z",
    location: "Main hall",
    online_url: null,
    status: "draft",
    registration_state: null,
    timing_state: null,
    ticket_types: [
      {
        id: "t1",
        name: "General",
        price_minor: 150000,
        currency: "PKR",
        capacity: 50,
        sales_open_at: null,
        sales_close_at: null,
        is_active: true,
        is_available: true,
      },
    ],
    ...overrides,
  };
}

function renderCreate() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events/new`]}>
      <Routes>
        <Route path="/organizations/:organizationId/events/new" element={<EventFormRoute />} />
        <Route path="/organizations/:organizationId/events" element={<p>events list</p>} />
        <Route path="*" element={<p>elsewhere</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function renderEdit() {
  return render(
    <MemoryRouter initialEntries={[`/organizations/${ORG}/events/${EVENT_ID}/edit`]}>
      <Routes>
        <Route
          path="/organizations/:organizationId/events/:eventId/edit"
          element={<EventFormRoute />}
        />
        <Route path="/organizations/:organizationId/events" element={<p>events list</p>} />
        <Route path="*" element={<p>elsewhere</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function advanced(): HTMLDetailsElement {
  return screen.getByText("Advanced options").closest("details") as HTMLDetailsElement;
}

async function submit(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.event.current = savedEvent();
});

describe("EventFormRoute", () => {
  it("keeps the advanced section collapsed by default", () => {
    renderCreate();
    expect(advanced().open).toBe(false);
    expect(screen.getByLabelText("Title")).toBeTruthy();
  });

  it("shows validation messages and sends nothing for an empty form", async () => {
    renderCreate();
    await submit("Create event");
    expect(await screen.findByText("Use 3 to 120 characters.")).toBeTruthy();
    expect(screen.getAllByText("Enter a date and time.")).toHaveLength(2);
    expect(mocks.createEvent).not.toHaveBeenCalled();
  });

  it("rejects an end before the start", async () => {
    renderCreate();
    type("Title", "Open day");
    type("Starts", "2030-05-01T12:00");
    type("Ends", "2030-05-01T11:00");
    await submit("Create event");
    expect(await screen.findByText("End must be after the start.")).toBeTruthy();
    expect(mocks.createEvent).not.toHaveBeenCalled();
  });

  it("opens the advanced section when a field inside it is invalid", async () => {
    renderCreate();
    type("Title", "Open day");
    type("Starts", "2030-05-01T10:00");
    type("Ends", "2030-05-01T12:00");
    fireEvent.change(screen.getByLabelText("Registration opens"), {
      target: { value: "2030-04-20T10:00" },
    });
    fireEvent.change(screen.getByLabelText("Registration closes"), {
      target: { value: "2030-04-10T10:00" },
    });
    await submit("Create event");
    expect(await screen.findByText("Registration must close after it opens.")).toBeTruthy();
    await waitFor(() => expect(advanced().open).toBe(true));
  });

  it("converts local times to UTC and sends no forbidden field on create", async () => {
    mocks.createEvent.mockResolvedValue(savedEvent({ ticket_types: [] }));
    renderCreate();
    type("Title", "  Open day  ");
    type("Starts", "2030-05-01T10:00");
    type("Ends", "2030-05-01T12:30");
    type("Location", "Library");
    await submit("Create event");

    await waitFor(() => expect(mocks.createEvent).toHaveBeenCalledTimes(1));
    const body = mocks.createEvent.mock.calls[0]?.[0] as Record<string, unknown>;
    expect(body).toEqual({
      title: "Open day",
      format: "physical",
      visibility: "public",
      cost_designation: "free",
      starts_at: new Date(2030, 4, 1, 10, 0).toISOString(),
      ends_at: new Date(2030, 4, 1, 12, 30).toISOString(),
      location: "Library",
    });
    for (const field of FORBIDDEN_FIELDS) expect(body).not.toHaveProperty(field);
    // Saving returns to the events list.
    expect(await screen.findByText("events list")).toBeTruthy();
  });

  it("converts PKR to minor units when saving an edited ticket price", async () => {
    mocks.updateTicket.mockResolvedValue({
      ...savedEvent().ticket_types[0],
      price_minor: 250050,
    });
    renderEdit();
    const price = await screen.findByLabelText("Price (PKR)");
    expect((price as HTMLInputElement).value).toBe("1500");
    fireEvent.change(price, { target: { value: "2500.50" } });
    await submit("Save changes");

    await waitFor(() => expect(mocks.updateTicket).toHaveBeenCalledTimes(1));
    expect(mocks.updateTicket).toHaveBeenCalledWith({
      ticketTypeId: "t1",
      patch: { price_minor: 250050 },
    });
    expect(mocks.updateEvent).not.toHaveBeenCalled();
  });

  it("rejects an invalid PKR amount", async () => {
    renderEdit();
    fireEvent.change(await screen.findByLabelText("Price (PKR)"), { target: { value: "12.345" } });
    await submit("Save changes");
    expect(
      await screen.findByText("Enter an amount above 0 in PKR, with up to two decimals."),
    ).toBeTruthy();
    expect(mocks.updateTicket).not.toHaveBeenCalled();
  });

  it("sends only changed event fields on edit", async () => {
    mocks.updateEvent.mockResolvedValue(savedEvent({ title: "Gala 2030" }));
    renderEdit();
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Gala 2030" } });
    await submit("Save changes");
    await waitFor(() => expect(mocks.updateEvent).toHaveBeenCalledTimes(1));
    expect(mocks.updateEvent).toHaveBeenCalledWith({ title: "Gala 2030" });
    expect(mocks.updateTicket).not.toHaveBeenCalled();
  });

  it("shows a mapped message when the server rejects the save", async () => {
    mocks.updateEvent.mockRejectedValue(
      new ApiError({ status: 409, code: "event_field_locked", message: "locked" }),
    );
    renderEdit();
    fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Gala 2030" } });
    await submit("Save changes");
    expect((await screen.findByRole("alert")).textContent).toContain(
      "That change is not allowed once the event is published",
    );
  });

  it("builds a payload from the helper with UTC instants", () => {
    const values = {
      ...defaultEventFormValues(),
      title: "Meetup",
      starts_at: "2030-06-01T09:00",
      ends_at: "2030-06-01T10:00",
    };
    const input = buildEventInput(values);
    expect(input.starts_at).toBe(localInputToUtcIso("2030-06-01T09:00"));
    expect(Object.keys(input).sort()).toEqual(
      ["cost_designation", "ends_at", "format", "starts_at", "title", "visibility"].sort(),
    );
  });
});
