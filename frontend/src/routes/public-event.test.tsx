import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import type { EventModel, PublicEvent, RegistrationCreated } from "@/lib/api/events";

const mocks = vi.hoisted(() => ({
  session: { status: "authenticated" } as { status: string },
  publicQuery: {} as Record<string, unknown>,
  orgsQuery: {} as Record<string, unknown>,
  detailQuery: {} as Record<string, unknown>,
  mutate: vi.fn(),
}));

vi.mock("@/lib/auth/session-store", () => ({ useSession: () => mocks.session }));
vi.mock("@/lib/api/organizations", () => ({ useMyOrganizations: () => mocks.orgsQuery }));
vi.mock("@/lib/api/events", () => ({
  usePublicEvent: () => mocks.publicQuery,
  useEvent: () => mocks.detailQuery,
  useRegisterForEvent: () => ({ mutate: mocks.mutate, isPending: false }),
}));

import { PublicEventRoute } from "./public-event";

const ORG_ID = "11111111-1111-1111-1111-111111111111";

function publicEvent(overrides: Partial<PublicEvent> = {}): PublicEvent {
  return {
    id: "evt-1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    location: "Main hall",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    cost_designation: "free",
    registration_state: "registration_open",
    timing_state: null,
    ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
    ...overrides,
  };
}

function detail(overrides: Partial<EventModel> = {}): EventModel {
  return {
    id: "evt-1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    visibility: "public",
    cost_designation: "free",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    registration_opens_at: "2030-04-01T00:00:00Z",
    registration_closes_at: "2030-04-30T00:00:00Z",
    status: "published",
    registration_state: "registration_open",
    timing_state: null,
    ticket_types: [
      {
        id: "tt-1",
        name: "General",
        price_minor: 0,
        currency: "PKR",
        is_available: true,
        is_active: true,
      },
    ],
    my_registration_id: null,
    ...overrides,
  } as EventModel;
}

function created(overrides: Partial<RegistrationCreated> = {}): RegistrationCreated {
  return {
    id: "reg-1",
    event_id: "evt-1",
    ticket_type_id: "tt-1",
    ticket_type_name: "General",
    status: "confirmed",
    price_minor_snapshot: 0,
    currency: "PKR",
    created_at: "2030-04-02T00:00:00Z",
    ticket_token: "opaque-token-value",
    ticket_version: 1,
    ...overrides,
  };
}

function setup(
  opts: {
    status?: string;
    pub?: PublicEvent;
    member?: boolean;
    detail?: EventModel;
    publicQuery?: Record<string, unknown>;
  } = {},
) {
  mocks.session = { status: opts.status ?? "authenticated" };
  mocks.publicQuery = opts.publicQuery ?? {
    isPending: false,
    isError: false,
    data: opts.pub ?? publicEvent(),
  };
  mocks.orgsQuery = {
    isPending: false,
    isError: false,
    data: { items: opts.member === false ? [] : [{ id: ORG_ID, slug: "chess" }] },
  };
  mocks.detailQuery = {
    isPending: false,
    isError: false,
    data: opts.detail ?? detail(),
    refetch: vi.fn(),
  };
  return render(
    <MemoryRouter initialEntries={["/o/chess/events/evt-1"]}>
      <Routes>
        <Route path="/o/:slug/events/:eventId" element={<PublicEventRoute />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  mocks.mutate.mockReset();
});

describe("PublicEventRoute states", () => {
  it("shows the event and a sign-in prompt when signed out", () => {
    setup({ status: "unauthenticated" });
    expect(screen.getByRole("heading", { name: "Spring Meetup" })).toBeTruthy();
    expect(screen.getByTestId("public-event-sign-in")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toContain(
      "/sign-in?next=",
    );
    expect(screen.queryByRole("button", { name: "Register" })).toBeNull();
  });

  it("asks a non-member to join", () => {
    setup({ member: false });
    expect(screen.getByTestId("public-event-join")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Join organization" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Register" })).toBeNull();
  });

  it("shows an enabled Register button for an upcoming open event", () => {
    setup();
    expect(screen.getByText("Registration open")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Register" }) as HTMLButtonElement).disabled).toBe(
      false,
    );
  });

  it("disables Register with a reason when registration is closed", () => {
    setup({ pub: publicEvent({ registration_state: "registration_closed" }) });
    expect((screen.getByRole("button", { name: "Register" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(screen.getByText("Registration is closed.")).toBeTruthy();
  });

  it("disables Register with a reason when the event is full", () => {
    setup({
      pub: publicEvent({
        ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: false }],
      }),
      detail: detail({
        ticket_types: [
          {
            id: "tt-1",
            name: "General",
            price_minor: 0,
            currency: "PKR",
            is_available: false,
            is_active: true,
          },
        ],
      }),
    });
    expect((screen.getByRole("button", { name: "Register" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(screen.getByText("This event is full or has no tickets on sale.")).toBeTruthy();
  });

  it("disables Register with a reason when the event is cancelled", () => {
    setup({ detail: detail({ status: "cancelled" }) });
    expect((screen.getByRole("button", { name: "Register" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(screen.getByText("This event has been cancelled.")).toBeTruthy();
  });

  it("shows event not found on a 404", () => {
    setup({
      publicQuery: {
        isPending: false,
        isError: true,
        error: new ApiError({ status: 404, code: "not_found", message: "x" }),
      },
    });
    expect(screen.getByTestId("public-event-not-found")).toBeTruthy();
  });
});

describe("PublicEventRoute registration", () => {
  it("shows the QR ticket after a free registration succeeds", () => {
    mocks.mutate.mockImplementation((_id, handlers) => handlers.onSuccess(created()));
    const { container } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(mocks.mutate).toHaveBeenCalledWith("tt-1", expect.anything());
    expect(screen.getByTestId("public-event-ticket")).toBeTruthy();
    expect(container.querySelector("svg")).not.toBeNull();
    expect(screen.getByText("Registered")).toBeTruthy();
  });

  it("shows pending payment with no QR and no payment-success wording", () => {
    mocks.mutate.mockImplementation((_id, handlers) =>
      handlers.onSuccess(
        created({ status: "pending_payment", ticket_token: null, price_minor_snapshot: 5000 }),
      ),
    );
    const { container } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(screen.getByTestId("public-event-pending")).toBeTruthy();
    expect(screen.getByText("Pending payment")).toBeTruthy();
    expect(screen.queryByTestId("public-event-ticket")).toBeNull();
    expect(container.querySelector("svg[role='img']")).toBeNull();
    expect(screen.queryByTitle("Your ticket QR code")).toBeNull();
    expect(document.body.textContent ?? "").not.toMatch(
      /payment (successful|received|confirmed|complete)|paid/i,
    );
  });

  it.each([
    ["event_full", "This event is full."],
    ["already_registered", "You are already registered for this event."],
    ["registration_closed", "Registration for this event is closed."],
    ["event_cancelled", "This event has been cancelled."],
  ])("shows a specific message for %s", (code, message) => {
    mocks.mutate.mockImplementation((_id, handlers) =>
      handlers.onError(new ApiError({ status: 409, code, message: "server text" })),
    );
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(screen.getByRole("alert").textContent).toBe(message);
  });
});
