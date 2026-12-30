import { expect, type Page, type Route } from "@playwright/test";

// Mocked Supabase Auth boundary and Joro API for the demo walk. Public endpoints answer 404, so
// public screens fall back to the demo layer. Tokens are unsigned development-simulation values.

export const USER_ID = "00000000-0000-4000-8000-000000000008";
export const ORG_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
export const EVENT_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";
const EMAIL = "organizer@example.test";

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*",
  "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
};

function token(): string {
  const b64 = (v: object) => Buffer.from(JSON.stringify(v)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  return `${b64({ alg: "HS256", typ: "JWT" })}.${b64({ sub: USER_ID, aud: "authenticated", role: "authenticated", email: EMAIL, iat: now, exp: now + 3600 })}.development-simulation`;
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    headers: CORS,
    body: JSON.stringify(body),
  });
}

const DAY = 86_400_000;
const iso = (offsetDays: number, hours = 0) =>
  new Date(Date.now() + offsetDays * DAY + hours * 3_600_000).toISOString();

const event = () => ({
  id: EVENT_ID,
  title: "Spring Meetup",
  description: "An evening of talks and games.",
  format: "physical",
  visibility: "public",
  cost_designation: "free",
  starts_at: iso(7),
  ends_at: iso(7, 3),
  registration_opens_at: iso(-1),
  registration_closes_at: iso(6),
  location: "Main hall",
  online_url: null,
  status: "published",
  registration_state: "registration_open",
  timing_state: null,
  published_at: iso(-1),
  cancelled_at: null,
  cancel_reason: null,
  ticket_types: [
    {
      id: "t1",
      name: "General",
      price_minor: 0,
      currency: "PKR",
      capacity: 50,
      sales_open_at: null,
      sales_close_at: null,
      is_active: true,
      is_available: true,
    },
  ],
  my_registration_id: null,
  registration_counts: { confirmed: 12 },
});

/** Opaque test value in the shape of a ticket token (43 URL-safe characters). Not a secret. */
export const GUEST_TOKEN = "Dev-simulation-ticket-token-0000000000000AB";

const publicEvent = () => ({
  id: EVENT_ID,
  title: "Spring Meetup",
  description: "An evening of talks and games.",
  format: "physical",
  location: "Main hall",
  starts_at: iso(7),
  ends_at: iso(7, 3),
  cost_designation: "free",
  registration_state: "registration_open",
  timing_state: null,
  ticket_types: [{ name: "General", price_minor: 0, currency: "PKR", is_available: true }],
});

const searchEvents = () =>
  [
    ["Spring Meetup", "Chess Circle", "Community", "community", 7, true],
    ["Robot Build Night", "Robotics Society", "Professional and academic", "professional", 5, true],
    ["Debate Final", "Debating Society", "Arts and culture", "arts", 9, false],
  ].map(([title, org, label, code, days, available], index) => ({
    ...publicEvent(),
    id: index === 0 ? EVENT_ID : `eeeeeeee-eeee-4eee-8eee-00000000000${index}`,
    title,
    starts_at: iso(days as number),
    ends_at: iso(days as number, 3),
    organization_slug: index === 0 ? "chess-circle" : `society-${index}`,
    organization_name: org,
    category_code: code,
    category_label: label,
    ticket_types: [
      { name: "General", price_minor: 0, currency: "PKR", is_available: available as boolean },
    ],
  }));

const role = (id: string, template: string, name: string) => ({
  id,
  name,
  description: "",
  template_key: template,
  is_locked: template === "owner",
  permission_codes: [],
  member_count: 1,
  created_at: "2025-01-01T00:00:00Z",
  updated_at: "2025-01-01T00:00:00Z",
});

const roles = () => [
  role("role-owner", "owner", "Owner"),
  role("role-admin", "administrator", "Administrator"),
  role("role-staff", "check_in_staff", "Check-in Staff"),
  role("role-member", "member", "Member"),
];

const member = (id: string, name: string, email: string, extra: Record<string, unknown>) => ({
  id,
  user_id: `u-${id}`,
  display_name: name,
  email,
  status: "active",
  is_owner: false,
  roles: [],
  requested_at: null,
  joined_at: "2025-01-01T00:00:00Z",
  status_changed_at: "2025-01-01T00:00:00Z",
  ...extra,
});

const members = () => [
  member("m1", "Ayesha Khan", EMAIL, { is_owner: true }),
  member("m2", "Bilal Ahmed", "bilal@example.org", {
    roles: [{ id: "role-admin", name: "Administrator" }],
  }),
  member("m3", "Sara Malik", "sara@example.org", {
    roles: [{ id: "role-staff", name: "Check-in Staff" }],
  }),
];

const organization = {
  id: ORG_ID,
  slug: "chess-circle",
  name: "Chess Circle",
  description: "Weekly chess for everyone.",
  category_code: "community",
  category_label: "Community",
  logo_path: null,
  currency: "PKR",
  status: "approved",
  is_owner: true,
  status_reason: null,
  created_at: "2025-01-01T00:00:00Z",
  updated_at: "2025-01-01T00:00:00Z",
};

export async function mockBackend(page: Page) {
  const user = {
    id: USER_ID,
    aud: "authenticated",
    role: "authenticated",
    email: EMAIL,
    email_confirmed_at: "2025-01-01T00:00:00Z",
    app_metadata: {},
    user_metadata: {},
    created_at: "2025-01-01T00:00:00Z",
  };
  await page.route("**/auth/v1/**", async (route) => {
    if (route.request().method() === "OPTIONS")
      return route.fulfill({ status: 204, headers: CORS });
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/token")) {
      return json(route, 200, {
        access_token: token(),
        refresh_token: "development-simulation-refresh",
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        user,
      });
    }
    if (path.endsWith("/user")) return json(route, 200, user);
    if (path.endsWith("/logout")) return route.fulfill({ status: 204, headers: CORS });
    return json(route, 404, { code: "not_found", message: "not mocked" });
  });
  await page.route("**/api/v1/**", async (route) => {
    if (route.request().method() === "OPTIONS")
      return route.fulfill({ status: 204, headers: CORS });
    const path = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    const base = `/organizations/${ORG_ID}`;
    const page1 = (items: unknown[]) => ({ items, next_cursor: null });
    if (path === "/me") {
      return json(route, 200, {
        id: USER_ID,
        email: EMAIL,
        email_verified: true,
        display_name: "Ayesha Khan",
        deactivation_requested: false,
        created_at: "2025-01-01T00:00:00Z",
      });
    }
    if (path === "/me/organizations") {
      return json(route, 200, {
        is_platform_admin: true,
        items: [
          {
            id: ORG_ID,
            slug: organization.slug,
            name: organization.name,
            status: "approved",
            is_owner: true,
          },
        ],
      });
    }
    if (path === base) return json(route, 200, organization);
    if (path === `${base}/me/permissions`) {
      return json(route, 200, { membership_id: "m1", is_owner: true, permissions: [] });
    }
    if (path === `${base}/events`) return json(route, 200, page1([event()]));
    if (path === `${base}/events/${EVENT_ID}`) return json(route, 200, event());
    if (path === `${base}/events/${EVENT_ID}/registrations`) {
      return json(
        route,
        200,
        page1([
          {
            registration_id: "r1",
            display_name: "Amna Khan",
            ticket_type_name: "General",
            status: "confirmed",
            registered_at: iso(-1),
          },
        ]),
      );
    }
    if (path === `${base}/events/${EVENT_ID}/attendance`) {
      return json(route, 200, {
        confirmed_count: 1,
        checked_in_count: 0,
        not_checked_in_count: 1,
        next_cursor: null,
        items: [
          {
            registration_id: "r1",
            display_name: "Amna Khan",
            ticket_type_name: "General",
            status: "confirmed",
            registered_at: iso(-1),
            checked_in_at: null,
            check_in_id: null,
            check_in_method: null,
          },
        ],
      });
    }
    // Spec 09: real-API answers for the five screens that left the demo layer.
    if (path === "/public/events") return json(route, 200, page1(searchEvents()));
    if (path === `/public/organizations/${organization.slug}/events/${EVENT_ID}`) {
      return json(route, 200, publicEvent());
    }
    if (
      path === `/public/organizations/${organization.slug}/events/${EVENT_ID}/registrations` &&
      route.request().method() === "POST"
    ) {
      return json(route, 201, {
        registration_id: "r-guest",
        status: "confirmed",
        ticket_token: GUEST_TOKEN,
      });
    }
    if (path === "/public/tickets/lookup") {
      const body = route.request().postDataJSON() as { token?: string };
      if (body.token !== GUEST_TOKEN) {
        return json(route, 404, {
          error: { code: "not_found", message: "Resource not found.", request_id: "e2e" },
        });
      }
      return json(route, 200, {
        registration_id: "r-guest",
        ticket_token: GUEST_TOKEN,
        status: "confirmed",
        event_title: "Spring Meetup",
        starts_at: iso(7),
        ends_at: iso(7, 3),
        format: "physical",
        location: "Main hall",
        organization_name: organization.name,
        holder_name: "Ayesha Noor",
      });
    }
    if (path === `${base}/dashboard`) {
      return json(route, 200, {
        upcoming_events: 3,
        registrations_this_week: 18,
        check_in_rate: 0.75,
        checked_in_count: 9,
        confirmed_count: 12,
      });
    }
    if (path === `${base}/memberships`) {
      return json(route, 200, { items: members(), total: 3, limit: 25, offset: 0 });
    }
    if (path === `${base}/roles`) return json(route, 200, roles());
    if (path === `${base}/invitations`) {
      return json(route, 200, { items: [], total: 0, limit: 10, offset: 0 });
    }
    if (path === "/organization-categories") {
      return json(route, 200, [
        { id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", code: "community", label: "Community" },
      ]);
    }
    if (path === "/platform/organizations") {
      const { is_owner: _omit, ...row } = organization;
      void _omit;
      return json(route, 200, [
        {
          ...row,
          id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
          name: "Harbor Arts Collective",
          slug: "harbor-arts",
          status: "pending",
          created_by: USER_ID,
          decided_by: null,
          decided_at: null,
        },
      ]);
    }
    return json(route, 404, {
      error: { code: "not_found", message: "Resource not found.", request_id: "e2e" },
    });
  });
}

export async function signIn(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/profile$/);
}

export async function expectNoHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate<{
    scrollWidth: number;
    clientWidth: number;
  }>(
    "({ scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth })",
  );
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

export type ScreenVisit = {
  name: string;
  path: string;
  heading: RegExp | string;
  demo: boolean;
  signedIn: boolean;
};

const ORG = `/organizations/${ORG_ID}`;

/** Every version 1 screen, with whether it reads the demo layer in demo mode. */
export const SCREENS: readonly ScreenVisit[] = [
  {
    name: "landing",
    path: "/",
    heading: /Your community operations/,
    demo: false,
    signedIn: false,
  },
  { name: "explore", path: "/explore", heading: "Explore events", demo: false, signedIn: false },
  {
    name: "organization-page",
    path: "/s/demo-robotics-society",
    heading: "Robotics Society",
    demo: true,
    signedIn: false,
  },
  {
    name: "event-page",
    path: "/s/demo-robotics-society/events/demo-event-1",
    heading: "Robot Build Night",
    demo: true,
    signedIn: false,
  },
  {
    name: "event-register",
    path: `/s/chess-circle/events/${EVENT_ID}/register`,
    heading: "Register",
    demo: false,
    signedIn: false,
  },
  {
    name: "event-register-demo",
    path: "/s/demo-robotics-society/events/demo-event-1/register",
    heading: "Register",
    demo: true,
    signedIn: false,
  },
  { name: "my-tickets", path: "/my-tickets", heading: "My tickets", demo: false, signedIn: false },
  { name: "profile", path: "/profile", heading: "Profile", demo: false, signedIn: true },
  {
    name: "organization-new",
    path: "/organizations/new",
    heading: "Apply for an organization",
    demo: false,
    signedIn: true,
  },
  { name: "dashboard", path: ORG, heading: "Chess Circle", demo: false, signedIn: true },
  { name: "events", path: `${ORG}/events`, heading: "Events", demo: false, signedIn: true },
  {
    name: "event-form",
    path: `${ORG}/events/${EVENT_ID}/edit`,
    heading: /Edit event|Spring Meetup/,
    demo: false,
    signedIn: true,
  },
  {
    name: "registrations",
    path: `${ORG}/events/${EVENT_ID}/registrations`,
    heading: /Participants|Registrations|Spring Meetup/,
    demo: false,
    signedIn: true,
  },
  {
    name: "check-in",
    path: `${ORG}/events/${EVENT_ID}/attendance`,
    heading: /Attendance|Check-in|Spring Meetup/,
    demo: false,
    signedIn: true,
  },
  { name: "team", path: `${ORG}/members`, heading: "Team", demo: false, signedIn: true },
  {
    name: "platform-approvals",
    path: "/platform/organizations",
    heading: "Organizations waiting for approval",
    demo: false,
    signedIn: true,
  },
];
