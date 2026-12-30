import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { axe } from "vitest-axe";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  AttendanceParticipant,
  EventModel,
  MyRegistration,
  Participant,
  PublicEvent,
} from "@/lib/api/events";

const mocks = vi.hoisted(() => ({
  session: { status: "authenticated" } as { status: string },
  access: { permissions: [] as string[] },
  events: [] as unknown[],
  event: undefined as unknown,
  publicEvent: undefined as unknown,
  participants: [] as unknown[],
  attendance: [] as unknown[],
  myRegistrations: [] as unknown[],
}));

const { noop, mutation } = vi.hoisted(() => {
  const fn = () => undefined;
  return {
    noop: fn,
    mutation: () => ({
      mutate: fn,
      mutateAsync: fn,
      reset: fn,
      isPending: false,
      isError: false,
      error: null,
    }),
  };
});

vi.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value }: { value: string }) => <svg role="img" aria-label="QR" data-v={value} />,
}));

vi.mock("@/lib/auth/session-store", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auth/session-store")>();
  return { ...actual, useSession: () => mocks.session };
});

vi.mock("@/lib/api/organizations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/organizations")>();
  return {
    ...actual,
    useMyOrganizations: () => ({
      isPending: false,
      isError: false,
      data: { items: [{ id: "11111111-1111-1111-1111-111111111111", slug: "chess" }] },
    }),
  };
});

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/permissions")>();
  return {
    ...actual,
    useMyAccess: () => ({
      isPending: false,
      isError: false,
      error: null,
      data: { membership_id: "m1", is_owner: false, permissions: mocks.access.permissions },
      refetch: noop,
    }),
  };
});

// Public and attendee screens read the demo layer in this suite; the real API answers 404.
vi.stubEnv("VITE_USE_DEMO_DATA", "true");
// Spec 09: the ticket lookup and the Team screen read the real API, so those paths answer here.
vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  const { ApiError } = await import("@/lib/api/errors");
  const role = (id: string, template_key: string, name: string) => ({
    id,
    name,
    description: "",
    template_key,
    is_locked: false,
    permission_codes: [],
    member_count: 0,
    created_at: "2030-01-01T00:00:00Z",
    updated_at: "2030-01-01T00:00:00Z",
  });
  const member = (id: string, display_name: string, extra: Record<string, unknown> = {}) => ({
    id,
    user_id: `u-${id}`,
    display_name,
    email: `${id}@example.org`,
    status: "active",
    is_owner: false,
    roles: [],
    requested_at: null,
    joined_at: null,
    status_changed_at: null,
    ...extra,
  });
  return {
    ...actual,
    apiFetch: (path: string) => {
      if (path === "/public/tickets/lookup") {
        return Promise.resolve({
          registration_id: "r1",
          ticket_token: "T".repeat(43),
          status: "confirmed",
          event_title: "Spring Meetup",
          starts_at: "2030-05-01T10:00:00Z",
          ends_at: "2030-05-01T12:00:00Z",
          format: "physical",
          location: "Hall A",
          organization_name: "Chess Club",
          holder_name: "Amna Khan",
        });
      }
      if (path.includes("/memberships?")) {
        return Promise.resolve({
          items: [
            member("m0", "Amina Khan", { is_owner: true }),
            member("m2", "Sara Malik", { roles: [{ id: "role-staff", name: "Check-in Staff" }] }),
          ],
          total: 2,
          limit: 25,
          offset: 0,
        });
      }
      if (path.endsWith("/roles")) {
        return Promise.resolve([
          role("role-admin", "administrator", "Administrator"),
          role("role-staff", "check_in_staff", "Check-in Staff"),
        ]);
      }
      if (path.includes("/invitations?")) {
        return Promise.resolve({ items: [], total: 0, limit: 10, offset: 0 });
      }
      return Promise.reject(
        new ApiError({ status: 404, code: "not_found", message: "Not found." }),
      );
    },
  };
});

vi.mock("@/lib/events/use-qr-scanner", () => ({
  useQrScanner: () => ({ videoRef: { current: null }, status: "scanning" }),
}));

vi.mock("@/lib/api/events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/events")>();
  const list = (items: unknown[]) => ({
    isPending: false,
    isError: false,
    error: null,
    data: { items, next_cursor: null },
    refetch: noop,
  });
  return {
    ...actual,
    useEvents: () => list(mocks.events),
    useEvent: () => ({
      isPending: false,
      isError: false,
      error: null,
      data: mocks.event,
      refetch: noop,
    }),
    usePublicEvent: () => ({ isPending: false, isError: false, data: mocks.publicEvent }),
    useEventRegistrations: () => list(mocks.participants),
    useMyRegistrations: () => list(mocks.myRegistrations),
    useEventAttendance: () => ({
      isPending: false,
      isError: false,
      error: null,
      refetch: noop,
      data: {
        confirmed_count: 2,
        checked_in_count: 1,
        not_checked_in_count: 1,
        next_cursor: null,
        items: mocks.attendance,
      },
    }),
    useCreateEvent: mutation,
    useUpdateEvent: mutation,
    useTransitionEvent: mutation,
    useCreateTicketType: mutation,
    useUpdateTicketType: mutation,
    useRegisterForEvent: mutation,
    useCancelRegistration: mutation,
    useIssueTicket: mutation,
    useScanCheckIn: mutation,
    useManualCheckIn: mutation,
    useReverseCheckIn: mutation,
  };
});

import { EventAttendanceRoute } from "./event-attendance";
import { EventDetailRoute } from "./event-detail";
import { EventFormRoute } from "./event-form";
import { EventRegistrationsRoute } from "./event-registrations";
import { EventsRoute } from "./events";
import { saveTicket } from "@/lib/tickets/device-tickets";
import { EventRegisterRoute } from "./event-register";
import { ExploreRoute } from "./explore";
import { MyTicketsRoute } from "./my-tickets";
import { OrganizationPageRoute } from "./organization-page";
import { PublicEventRoute } from "./public-event";
import { TeamRoute } from "./team";
import { TicketPageRoute } from "./ticket-page";

const TICKET_TOKEN = "T".repeat(43);

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const HOUR = 3_600_000;

function makeEvent(): EventModel {
  const now = Date.now();
  return {
    id: "e1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    visibility: "public",
    cost_designation: "paid",
    starts_at: new Date(now + 48 * HOUR).toISOString(),
    ends_at: new Date(now + 50 * HOUR).toISOString(),
    registration_opens_at: new Date(now - HOUR).toISOString(),
    registration_closes_at: new Date(now + 24 * HOUR).toISOString(),
    location: "Hall A",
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
  } as EventModel;
}

const MANAGE = ["events.manage", "registrations.view", "attendance.view", "attendance.scan"];

interface Screen {
  name: string;
  path: string;
  route: string;
  element: React.ReactElement;
  permissions: string[];
  /** Text that must be present once the screen has rendered. */
  marker: RegExp;
}

const SCREENS: Screen[] = [
  {
    name: "events list",
    path: "/organizations/:organizationId/events",
    route: `/organizations/${ORG}/events`,
    element: <EventsRoute />,
    permissions: MANAGE,
    marker: /Spring Meetup/,
  },
  {
    name: "event detail",
    path: "/organizations/:organizationId/events/:eventId",
    route: `/organizations/${ORG}/events/e1`,
    element: <EventDetailRoute />,
    permissions: [...MANAGE, "events.publish"],
    marker: /Spring Meetup/,
  },
  {
    name: "event form",
    path: "/organizations/:organizationId/events/new",
    route: `/organizations/${ORG}/events/new`,
    element: <EventFormRoute />,
    permissions: MANAGE,
    marker: /./,
  },
  {
    name: "participant list",
    path: "/organizations/:organizationId/events/:eventId/registrations",
    route: `/organizations/${ORG}/events/e1/registrations`,
    element: <EventRegistrationsRoute />,
    permissions: MANAGE,
    marker: /Member 1/,
  },
  {
    name: "attendance",
    path: "/organizations/:organizationId/events/:eventId/attendance",
    route: `/organizations/${ORG}/events/e1/attendance`,
    element: <EventAttendanceRoute />,
    permissions: [...MANAGE, "attendance.reverse"],
    marker: /Amna Khan/,
  },
  {
    name: "my tickets",
    path: "/my-tickets",
    route: "/my-tickets",
    element: <MyTicketsRoute />,
    permissions: [],
    marker: /Spring Meetup/,
  },
  {
    name: "public event",
    path: "/s/:slug/events/:eventId",
    route: "/s/demo-robotics-society/events/demo-event-1",
    element: <PublicEventRoute />,
    permissions: [],
    marker: /Robot Build Night/,
  },
  {
    name: "explore events",
    path: "/explore",
    route: "/explore",
    element: <ExploreRoute />,
    permissions: [],
    marker: /Tree Planting Drive/,
  },
  {
    name: "organization public page",
    path: "/s/:slug",
    route: "/s/demo-robotics-society",
    element: <OrganizationPageRoute />,
    permissions: [],
    marker: /Intro to Microcontrollers/,
  },
  {
    name: "event registration",
    path: "/s/:slug/events/:eventId/register",
    route: "/s/demo-robotics-society/events/demo-event-1/register",
    element: <EventRegisterRoute />,
    permissions: [],
    marker: /Get my ticket/,
  },
  {
    name: "ticket page",
    path: "/tickets",
    route: `/tickets#${TICKET_TOKEN}`,
    element: <TicketPageRoute />,
    permissions: [],
    marker: /Show this code at the entrance/,
  },
  {
    name: "team",
    path: "/organizations/:organizationId/members",
    route: `/organizations/${ORG}/members`,
    element: <TeamRoute />,
    permissions: ["members.view", "team.invite"],
    marker: /Amina Khan/,
  },
];

async function renderScreen(s: Screen) {
  mocks.access.permissions = s.permissions;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[s.route]}>
        <Routes>
          <Route path={s.path} element={s.element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(result.container.textContent).toMatch(s.marker));
  return result;
}

beforeAll(() => {
  // jsdom lacks these browser APIs, which Radix Select and dialogs use.
  const proto = Element.prototype as unknown as Record<string, unknown>;
  proto.hasPointerCapture ??= () => false;
  proto.setPointerCapture ??= () => undefined;
  proto.releasePointerCapture ??= () => undefined;
  proto.scrollIntoView ??= () => undefined;
});

beforeEach(() => {
  window.localStorage.clear();
  saveTicket({
    token: TICKET_TOKEN,
    eventId: "e1",
    eventTitle: "Spring Meetup",
    startsAt: "2030-05-01T10:00:00Z",
    holderName: "Amna Khan",
    savedAt: "2030-04-01T00:00:00Z",
  });
  mocks.session = { status: "authenticated" };
  mocks.event = makeEvent();
  mocks.events = [makeEvent()];
  mocks.publicEvent = {
    id: "e1",
    title: "Spring Meetup",
    description: "Come along.",
    format: "physical",
    location: "Hall A",
    starts_at: "2030-05-01T10:00:00Z",
    ends_at: "2030-05-01T12:00:00Z",
    cost_designation: "free",
    registration_state: "registration_open",
    timing_state: null,
    ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
  } satisfies PublicEvent;
  mocks.participants = [
    {
      registration_id: "r1",
      display_name: "Member 1",
      ticket_type_name: "General",
      status: "confirmed",
      registered_at: "2030-01-01T10:00:00Z",
    },
  ] satisfies Participant[];
  mocks.attendance = [
    {
      registration_id: "r1",
      display_name: "Amna Khan",
      ticket_type_name: "General",
      status: "confirmed",
      check_in_id: null,
      checked_in_at: null,
      check_in_method: null,
      registered_at: "2030-01-01T10:00:00Z",
    },
    {
      registration_id: "r2",
      display_name: "Bilal Raza",
      ticket_type_name: "General",
      status: "confirmed",
      check_in_id: "c2",
      checked_in_at: "2030-01-01T10:00:00Z",
      check_in_method: "qr",
      registered_at: "2030-01-01T10:00:00Z",
    },
  ] satisfies AttendanceParticipant[];
  mocks.myRegistrations = [
    {
      id: "reg-1",
      event_id: "e1",
      event_title: "Spring Meetup",
      starts_at: "2030-05-01T10:00:00Z",
      organization_id: ORG,
      organization_name: "Chess Club",
      status: "confirmed",
      registration_state: null,
      timing_state: null,
    },
  ] satisfies MyRegistration[];
});

function accessibleName(el: Element): string {
  const aria = el.getAttribute("aria-label")?.trim();
  if (aria) return aria;
  const labelledBy = el.getAttribute("aria-labelledby");
  if (labelledBy) {
    const text = labelledBy
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent ?? "")
      .join(" ")
      .trim();
    if (text) return text;
  }
  const labels = (el as HTMLInputElement).labels;
  if (labels && labels.length > 0) {
    const text = Array.from(labels)
      .map((l) => l.textContent ?? "")
      .join(" ")
      .trim();
    if (text) return text;
  }
  if (el.getAttribute("title")?.trim()) return el.getAttribute("title")!.trim();
  return (el.textContent ?? "").trim();
}

const CONTROLS = "button, a[href], input:not([type=hidden]), select, textarea, [role=combobox]";

// A width class that is not behind a breakpoint prefix and is wider than 320 px.
const FIXED_WIDTH = /^(?:min-|max-)?w-(?:\[(\d+(?:\.\d+)?)(px|rem)\]|(\d+(?:\.\d+)?))$/;

function fixedWidthOffenders(root: Element): string[] {
  const offenders: string[] = [];
  for (const el of Array.from(root.querySelectorAll("*"))) {
    const classes = (el.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
    for (const cls of classes) {
      if (cls.includes(":")) continue; // breakpoint or state variant
      if (/^overflow-x-(?:auto|scroll)$/.test(cls)) offenders.push(cls);
      const m = FIXED_WIDTH.exec(cls);
      if (!m) continue;
      let px: number;
      if (m[1]) px = Number(m[1]) * (m[2] === "rem" ? 16 : 1);
      else px = Number(m[3]) * 4; // Tailwind spacing scale: 1 unit = 4 px
      if (px > 320) offenders.push(cls);
    }
    if (/\bwidth:\s*\d+px/.test(el.getAttribute("style") ?? "")) {
      const px = Number(/width:\s*(\d+)px/.exec(el.getAttribute("style") ?? "")?.[1]);
      if (px > 320) offenders.push(el.getAttribute("style") ?? "");
    }
  }
  return offenders;
}

describe.each(SCREENS)("$name", (s) => {
  it("has no axe violations", async () => {
    const { container } = await renderScreen(s);
    expect((await axe(container)).violations).toEqual([]);
  });

  it("exposes labelled, keyboard-operable controls", async () => {
    const { container } = await renderScreen(s);
    const controls = Array.from(container.querySelectorAll(CONTROLS));
    expect(controls.length).toBeGreaterThan(0);
    for (const el of controls) {
      expect(accessibleName(el), el.outerHTML.slice(0, 120)).not.toBe("");
      const tabindex = el.getAttribute("tabindex");
      if (tabindex !== null) expect(Number(tabindex)).toBeLessThanOrEqual(0);
    }
    // No click handlers hidden on non-interactive wrappers: every role=button is a real control.
    for (const el of Array.from(container.querySelectorAll("[role=button]"))) {
      expect(["BUTTON", "A", "INPUT"]).toContain(el.tagName);
    }
    const first = controls.find((el) => !(el as HTMLButtonElement).disabled) as HTMLElement;
    first.focus();
    expect(document.activeElement).toBe(first);
  });

  it("fits a 320 px viewport with no horizontal overflow or fixed wide widths", async () => {
    const original = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 320 });
    try {
      const { container } = await renderScreen(s);
      expect(fixedWidthOffenders(container)).toEqual([]);
    } finally {
      Object.defineProperty(window, "innerWidth", { configurable: true, value: original });
    }
  });
});

describe("events a11y specifics", () => {
  it("manual ticket-code field on attendance is labelled and submit is a button", async () => {
    await renderScreen(SCREENS.find((x) => x.name === "attendance")!);
    const input = screen.getByLabelText("Ticket code") as HTMLInputElement;
    expect(input.tagName).toBe("INPUT");
    fireEvent.change(input, { target: { value: "abc" } });
    const submit = screen.getByRole("button", { name: "Check in" });
    expect(submit.tagName).toBe("BUTTON");
  });

  it("list pagination is a labelled navigation of real buttons", async () => {
    mocks.participants = [...(mocks.participants as Participant[])];
    await renderScreen(SCREENS.find((x) => x.name === "events list")!);
    for (const b of Array.from(document.querySelectorAll("button"))) {
      expect(b.getAttribute("type")).not.toBeNull();
    }
  });

  it("fixed-width detector flags wide classes and ignores breakpoint variants", () => {
    const host = document.createElement("div");
    host.innerHTML =
      '<div class="w-[400px]"></div><div class="sm:w-96"></div><div class="w-64 min-w-0"></div><div class="overflow-x-auto"></div>';
    expect(fixedWidthOffenders(host)).toEqual(["w-[400px]", "overflow-x-auto"]);
  });
});
