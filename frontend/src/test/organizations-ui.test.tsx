import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RouterProvider } from "react-router";
import { axe } from "vitest-axe";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { configureApiFetch } from "@/lib/api/client";
import type { MyOrganizations, Organization } from "@/lib/api/organizations";
import type { PlatformOrganization } from "@/lib/api/platform";
import type { Session } from "@/lib/auth/auth-client";
import { SessionProvider } from "@/lib/auth/session-store";
import { readStored, writeStored } from "@/lib/org/current-organization";
import { createQueryClient } from "@/lib/query-client";
import { createTestRouter } from "@/router";

const mocks = vi.hoisted(() => ({
  listeners: [] as Array<(event: string, session: unknown) => void>,
  getSession: vi.fn(),
  signIn: vi.fn(),
  signUp: vi.fn(),
  signOut: vi.fn(),
  resendConfirmation: vi.fn(),
  requestPasswordReset: vi.fn(),
  updatePassword: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock("@/lib/auth/auth-client", () => ({
  getSession: mocks.getSession,
  signIn: mocks.signIn,
  signUp: mocks.signUp,
  signOut: mocks.signOut,
  resendConfirmation: mocks.resendConfirmation,
  requestPasswordReset: mocks.requestPasswordReset,
  updatePassword: mocks.updatePassword,
  refreshSession: mocks.refreshSession,
  onAuthStateChange: (cb: (event: string, session: Session | null) => void) => {
    const listener = cb as (event: string, session: unknown) => void;
    mocks.listeners.push(listener);
    return () => {
      mocks.listeners.splice(mocks.listeners.indexOf(listener), 1);
    };
  },
}));

const USER_ID = "11111111-1111-4111-8111-111111111111";
const OTHER_USER_ID = "22222222-2222-4222-8222-222222222222";
const ORG_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const ORG_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const CATEGORY = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const TOKEN = "access-token-abc123";

function makeSession(userId = USER_ID): Session {
  return {
    access_token: TOKEN,
    refresh_token: "refresh-token-xyz789",
    expires_in: 3600,
    token_type: "bearer",
    user: {
      id: userId,
      email: "member@example.test",
      email_confirmed_at: "2024-01-01T00:00:00Z",
      app_metadata: {},
      user_metadata: {},
      aud: "authenticated",
      created_at: "2024-01-01T00:00:00Z",
    },
  } as Session;
}

function emit(event: string, session: Session | null) {
  act(() => {
    for (const listener of [...mocks.listeners]) listener(event, session);
  });
}

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function envelope(code: string, message: string, status: number, details?: unknown) {
  return json({ error: { code, message, request_id: "req-1", details } }, status);
}

type Req = { method: string; path: string; search: string; body: unknown };
type Handler = (req: Req) => Response | Promise<Response> | undefined;

let handlers: Handler[];
let calls: Req[];
let queryClient: QueryClient;
let router: ReturnType<typeof createTestRouter>;
let myOrganizations: MyOrganizations;

function org(overrides: Partial<Organization> = {}): Organization {
  return {
    id: ORG_A,
    slug: "alpha-org",
    name: "Alpha Organization",
    description: "About alpha.",
    category_code: "community",
    category_label: "Community",
    logo_path: null,
    currency: "PKR",
    status: "approved",
    is_owner: true,
    created_at: "2025-01-01T00:00:00Z",
    updated_at: "2025-01-01T00:00:00Z",
    ...overrides,
  };
}

function platformOrg(overrides: Partial<PlatformOrganization> = {}): PlatformOrganization {
  return {
    id: ORG_A,
    slug: "alpha-org",
    name: "Alpha Organization",
    description: "",
    category_code: "community",
    category_label: "Community",
    logo_path: null,
    currency: "PKR",
    status: "pending",
    status_reason: null,
    created_by: USER_ID,
    decided_by: null,
    decided_at: null,
    created_at: "2025-01-02T00:00:00Z",
    updated_at: "2025-01-02T00:00:00Z",
    ...overrides,
  };
}

function when(method: string, path: string, respond: (req: Req) => Response | Promise<Response>) {
  handlers.unshift((req) =>
    req.method === method && req.path === path ? respond(req) : undefined,
  );
}

const fetchStub = vi.fn(async (url: string, init?: RequestInit) => {
  const parsed = new URL(url);
  const raw = typeof init?.body === "string" ? init.body : undefined;
  const req: Req = {
    method: init?.method ?? "GET",
    path: parsed.pathname.replace(/^\/api\/v1/, ""),
    search: parsed.search,
    body: raw === undefined ? undefined : JSON.parse(raw),
  };
  calls.push(req);
  for (const handler of handlers) {
    const result = handler(req);
    if (result) return result;
  }
  return envelope("not_found", "Not found.", 404);
});

function renderApp(path: string, session: Session | null = makeSession()) {
  mocks.getSession.mockResolvedValue({ ok: true, data: session });
  router = createTestRouter([path]);
  return render(
    <QueryClientProvider client={queryClient}>
      <SessionProvider>
        <RouterProvider router={router} />
      </SessionProvider>
    </QueryClientProvider>,
  );
}

function typeInto(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

/** Opens a Radix Select by its accessible name and picks an option. */
async function choose(triggerName: string | RegExp, optionName: string | RegExp) {
  const trigger = await screen.findByRole("combobox", { name: triggerName });
  fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false, pointerType: "mouse" });
  const option = await screen.findByRole("option", { name: optionName });
  fireEvent.click(option);
}

beforeAll(() => {
  // jsdom lacks these browser APIs, which Radix UI uses in Select and AlertDialog.
  const proto = Element.prototype as unknown as Record<string, unknown>;
  proto.hasPointerCapture ??= () => false;
  proto.setPointerCapture ??= () => undefined;
  proto.releasePointerCapture ??= () => undefined;
  proto.scrollIntoView ??= () => undefined;
  (globalThis as Record<string, unknown>).ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

beforeEach(() => {
  mocks.listeners.length = 0;
  for (const key of [
    "getSession",
    "signIn",
    "signUp",
    "signOut",
    "resendConfirmation",
    "requestPasswordReset",
    "updatePassword",
    "refreshSession",
  ] as const) {
    mocks[key].mockReset();
  }
  mocks.signOut.mockImplementation(() => {
    emit("SIGNED_OUT", null);
    return Promise.resolve({ ok: true, data: undefined });
  });
  window.localStorage.clear();
  queryClient = createQueryClient();
  queryClient.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } });
  calls = [];
  fetchStub.mockClear();
  myOrganizations = { items: [], is_platform_admin: false };
  handlers = [
    (req) =>
      req.method === "GET" && req.path === "/me"
        ? json({
            id: USER_ID,
            email: "member@example.test",
            email_verified: true,
            display_name: "Sam Member",
            deactivation_requested: false,
            created_at: "2024-01-01T00:00:00Z",
          })
        : undefined,
    (req) =>
      req.method === "GET" && req.path === "/me/organizations" ? json(myOrganizations) : undefined,
  ];
  configureApiFetch({
    apiBase: async () => "http://api.test/api/v1",
    getToken: async () => TOKEN,
    refresh: async () => null,
    signOut: async () => undefined,
    fetch: fetchStub as unknown as typeof fetch,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  configureApiFetch();
});

const categories = [
  { id: CATEGORY, code: "community", label: "Community" },
  { id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd", code: "sports", label: "Sports and recreation" },
];

describe("application form (/organizations/new)", () => {
  async function renderForm() {
    when("GET", "/organization-categories", () => json(categories));
    renderApp("/organizations/new");
    await screen.findByRole("heading", { name: "Apply for an organization" });
    await openDetails();
  }

  async function openDetails() {
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await screen.findByLabelText("Name");
  }

  async function submitForm() {
    fireEvent.click(screen.getByRole("button", { name: "Review application" }));
    fireEvent.click(await screen.findByRole("button", { name: "Submit application" }));
  }

  async function fillValid(slug = "chess-circle") {
    typeInto("Name", "Chess Circle");
    typeInto("Slug", slug);
    await choose(/category/i, "Community");
    typeInto("Description", "We play chess.");
  }

  it("shows loading, then the form with PKR as the default currency", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => (release = resolve));
    when("GET", "/organization-categories", async () => {
      await gate;
      return json(categories);
    });
    renderApp("/organizations/new");
    expect(await screen.findByText("Loading...")).toBeTruthy();
    release();
    await openDetails();
    expect((screen.getByLabelText("Currency") as HTMLInputElement).value).toBe("PKR");
  });

  it("shows field messages for invalid input and sends nothing", async () => {
    await renderForm();
    typeInto("Name", "ab");
    typeInto("Slug", "admin");
    typeInto("Currency", "pk");
    fireEvent.click(screen.getByRole("button", { name: "Review application" }));
    expect(await screen.findByText("Use 3 to 100 characters.")).toBeTruthy();
    expect(screen.getByText("This slug is reserved. Choose another.")).toBeTruthy();
    expect(screen.getByText("Choose a category.")).toBeTruthy();
    expect(screen.getByText("Use three uppercase letters, for example PKR.")).toBeTruthy();
    expect(screen.getByLabelText("Name").getAttribute("aria-invalid")).toBe("true");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("rejects a slug with spaces, non-ASCII letters, or a leading hyphen", async () => {
    // A text input cannot hold a newline, so the trailing-newline case is covered by the schema tests.
    await renderForm();
    for (const slug of ["ab cd", "caf\u00e9", "\u212aite", "-abc", "ab_c"]) {
      typeInto("Slug", slug);
      fireEvent.click(screen.getByRole("button", { name: "Review application" }));
      await screen.findByText(/Use 3 to 49 lowercase letters/);
      expect(calls.some((c) => c.method === "POST")).toBe(false);
    }
  });

  it("submits only the five application fields, lowercases the slug, and shows the pending confirmation", async () => {
    await renderForm();
    when("POST", "/organizations", () =>
      json(org({ id: ORG_B, slug: "chess-circle", name: "Chess Circle", status: "pending" }), 201),
    );
    await fillValid("Chess-Circle");
    await submitForm();

    const confirmation = await screen.findByTestId("application-submitted");
    expect(within(confirmation).getByText("Application pending review")).toBeTruthy();
    expect(
      within(confirmation).getByRole("link", { name: "View application" }).getAttribute("href"),
    ).toBe(`/organizations/${ORG_B}`);
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({
      name: "Chess Circle",
      slug: "chess-circle",
      category_id: CATEGORY,
      description: "We play chess.",
      currency: "PKR",
    });
    expect(JSON.stringify(post?.body)).not.toMatch(/organization_id|status|created_by|is_owner/);
  });

  it("shows a slug error and keeps the other values on 409 slug_taken", async () => {
    await renderForm();
    when("POST", "/organizations", () =>
      envelope("slug_taken", "That slug is already in use.", 409),
    );
    await fillValid();
    await submitForm();
    expect(await screen.findByText("That slug is already in use.")).toBeTruthy();
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Chess Circle");
    expect((screen.getByLabelText("Description") as HTMLTextAreaElement).value).toBe(
      "We play chess.",
    );
    expect((screen.getByLabelText("Slug") as HTMLInputElement).getAttribute("aria-invalid")).toBe(
      "true",
    );
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Slug")));
    expect(screen.queryByTestId("application-submitted")).toBeNull();
  });

  it("shows an alert on 409 pending_limit_reached", async () => {
    await renderForm();
    when("POST", "/organizations", () =>
      envelope(
        "pending_limit_reached",
        "You already have the maximum number of pending applications.",
        409,
      ),
    );
    await fillValid();
    await submitForm();
    const alert = await screen.findByTestId("pending-limit-alert");
    expect(alert.textContent).toContain("Too many pending applications");
  });

  it("maps a 422 detail to its field", async () => {
    await renderForm();
    when("POST", "/organizations", () =>
      envelope("validation_error", "Request validation failed.", 422, [
        { loc: ["body", "description"], msg: "Server says no." },
      ]),
    );
    await fillValid();
    await submitForm();
    expect(await screen.findByText("Server says no.")).toBeTruthy();
  });

  it("disables the button and shows progress while submitting", async () => {
    await renderForm();
    let finish: (r: Response) => void = () => undefined;
    when("POST", "/organizations", () => new Promise<Response>((resolve) => (finish = resolve)));
    await fillValid();
    await submitForm();
    const pending = await screen.findByRole("button", { name: "Submitting..." });
    expect((pending as HTMLButtonElement).disabled).toBe(true);
    finish(json(org({ id: ORG_B, status: "pending" }), 201));
    await screen.findByTestId("application-submitted");
  });

  it("shows an error state with retry when categories fail to load", async () => {
    let failing = true;
    when("GET", "/organization-categories", () =>
      failing ? envelope("internal_error", "An unexpected error occurred.", 500) : json(categories),
    );
    renderApp("/organizations/new");
    expect(await screen.findByTestId("application-error")).toBeTruthy();
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await openDetails();
  });

  it("shows the permission-denied state on 403", async () => {
    when("GET", "/organization-categories", () => envelope("forbidden", "Access denied.", 403));
    renderApp("/organizations/new");
    expect(await screen.findByTestId("application-permission-denied")).toBeTruthy();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("has no axe violations", async () => {
    await renderForm();
    const results = await axe(document.body);
    expect(results.violations).toEqual([]);
  });
});

describe("organization list (/organizations)", () => {
  it("shows loading, then an empty state with a call to action", async () => {
    renderApp("/organizations");
    expect(await screen.findByText("Loading your organizations...")).toBeTruthy();
    const empty = await screen.findByTestId("organizations-empty");
    const cta = within(empty).getByRole("link", { name: "Apply for an organization" });
    expect(cta.getAttribute("href")).toBe("/organizations/new");
  });

  it("lists organizations with their status and role, and links by ID", async () => {
    myOrganizations = {
      is_platform_admin: false,
      items: [
        {
          id: ORG_A,
          slug: "alpha-org",
          name: "Alpha Organization",
          status: "approved",
          is_owner: true,
        },
        {
          id: ORG_B,
          slug: "beta-org",
          name: "Beta Organization",
          status: "pending",
          is_owner: false,
        },
      ],
    };
    renderApp("/organizations");
    const link = await screen.findByRole("link", { name: "Alpha Organization" });
    expect(link.getAttribute("href")).toBe(`/organizations/${ORG_A}`);
    expect(screen.getByText("Approved · Owner")).toBeTruthy();
    expect(screen.getByText("Pending review")).toBeTruthy();
    expect(screen.queryByTestId("organizations-empty")).toBeNull();
  });

  it("renders markup in an organization name as plain text", async () => {
    const hostile = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    myOrganizations = {
      is_platform_admin: false,
      items: [{ id: ORG_A, slug: "alpha-org", name: hostile, status: "approved", is_owner: true }],
    };
    const { container } = renderApp("/organizations");
    await screen.findByRole("link", { name: hostile });
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("shows an error state and retries", async () => {
    let failing = true;
    handlers.unshift((req) =>
      req.method === "GET" && req.path === "/me/organizations" && failing
        ? envelope("internal_error", "An unexpected error occurred.", 500)
        : undefined,
    );
    renderApp("/organizations");
    expect(await screen.findByTestId("organizations-error")).toBeTruthy();
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByTestId("organizations-empty");
  });

  it("shows the permission-denied state on 403", async () => {
    handlers.unshift((req) =>
      req.method === "GET" && req.path === "/me/organizations"
        ? envelope("forbidden", "Access denied.", 403)
        : undefined,
    );
    renderApp("/organizations");
    expect(await screen.findByTestId("organizations-permission-denied")).toBeTruthy();
  });
});

describe("organization layout and status screens (/organizations/:id)", () => {
  it.each([
    ["pending", "Application under review"],
    ["rejected", "Application rejected"],
    ["suspended", "Organization suspended"],
  ] as const)("shows the %s status screen and no operational controls", async (status, title) => {
    when("GET", `/organizations/${ORG_A}`, () => json(org({ status, is_owner: false })));
    renderApp(`/organizations/${ORG_A}`);
    expect(await screen.findByText(title)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Alpha Organization" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save settings" })).toBeNull();
    expect(screen.queryByTestId("status-reason")).toBeNull();
    // The only navigation is the shared header.
    expect(screen.queryByRole("link", { name: /events|members|finance/i })).toBeNull();
  });

  it("shows the decision reason to the owner and nothing when there is none", async () => {
    when("GET", `/organizations/${ORG_A}`, () =>
      json(org({ status: "rejected", status_reason: "Missing documents.", is_owner: true })),
    );
    renderApp(`/organizations/${ORG_A}`);
    const reason = await screen.findByTestId("status-reason");
    expect(reason.textContent).toContain("Missing documents.");
  });

  it("does not show a reason line when the reason is empty", async () => {
    when("GET", `/organizations/${ORG_A}`, () =>
      json(org({ status: "suspended", status_reason: "   ", is_owner: true })),
    );
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByText("Organization suspended");
    expect(screen.queryByTestId("status-reason")).toBeNull();
  });

  it("renders a reason containing markup as plain text", async () => {
    const hostile = "<b onclick=alert(1)>bold</b>";
    when("GET", `/organizations/${ORG_A}`, () =>
      json(org({ status: "rejected", status_reason: hostile })),
    );
    const { container } = renderApp(`/organizations/${ORG_A}`);
    const reason = await screen.findByTestId("status-reason");
    expect(reason.textContent).toContain(hostile);
    expect(container.querySelector("b")).toBeNull();
  });

  it("shows the status screen when the detail call returns 403 organization_not_operational", async () => {
    myOrganizations = {
      is_platform_admin: false,
      items: [
        {
          id: ORG_A,
          slug: "alpha-org",
          name: "Alpha Organization",
          status: "suspended",
          is_owner: false,
        },
      ],
    };
    when("GET", `/organizations/${ORG_A}`, () =>
      envelope("organization_not_operational", "Organization is not operational.", 403),
    );
    renderApp(`/organizations/${ORG_A}`);
    expect(await screen.findByText("Organization suspended")).toBeTruthy();
  });

  it("shows the not-found state with a link back, and clears a stale stored ID", async () => {
    writeStored(USER_ID, ORG_A);
    when("GET", `/organizations/${ORG_A}`, () => envelope("not_found", "Resource not found.", 404));
    renderApp(`/organizations/${ORG_A}`);
    const notFound = await screen.findByTestId("organization-not-found");
    expect(
      within(notFound).getByRole("link", { name: "Back to organizations" }).getAttribute("href"),
    ).toBe("/organizations");
    await waitFor(() => expect(readStored(USER_ID)).toBeNull());
    // The same state for a foreign organization: no name, status, or other detail appears.
    expect(notFound.textContent).not.toMatch(/pending|approved|suspended|rejected/i);
  });

  it("shows an error state with retry for other failures", async () => {
    let failing = true;
    when("GET", `/organizations/${ORG_A}`, () =>
      failing ? envelope("internal_error", "An unexpected error occurred.", 500) : json(org()),
    );
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByTestId("organization-error");
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: "Alpha Organization" })).toBeTruthy();
  });

  it("remembers a loaded organization as the current organization", async () => {
    when("GET", `/organizations/${ORG_A}`, () => json(org()));
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByRole("heading", { name: "Alpha Organization" });
    await waitFor(() => expect(readStored(USER_ID)).toBe(ORG_A));
  });
});

describe("organization home settings", () => {
  it("shows the settings form to the owner and sends only name and description", async () => {
    let current = org();
    when("GET", `/organizations/${ORG_A}`, () => json(current));
    when("PATCH", `/organizations/${ORG_A}`, (req) => {
      current = { ...current, ...(req.body as object), updated_at: "2025-02-01T00:00:00Z" };
      return json(current);
    });
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByRole("heading", { name: "Settings" });
    typeInto("Name", "Alpha Renamed");
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toEqual({ name: "Alpha Renamed", description: "About alpha." });
    expect(screen.getByRole("heading", { level: 1, name: "Alpha Renamed" })).toBeTruthy();
  });

  it("hides the settings form from a member who is not the owner", async () => {
    when("GET", `/organizations/${ORG_A}`, () => json(org({ is_owner: false })));
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByRole("heading", { level: 1, name: "Alpha Organization" });
    expect(screen.queryByRole("button", { name: "Save settings" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Settings" })).toBeNull();
  });

  it("shows a permission message when the server refuses the update", async () => {
    when("GET", `/organizations/${ORG_A}`, () => json(org()));
    when("PATCH", `/organizations/${ORG_A}`, () => envelope("forbidden", "Access denied.", 403));
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByRole("heading", { name: "Settings" });
    typeInto("Name", "Another Name");
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(
      await screen.findByText("You do not have permission to change these settings."),
    ).toBeTruthy();
  });

  it("validates the name before sending", async () => {
    when("GET", `/organizations/${ORG_A}`, () => json(org()));
    renderApp(`/organizations/${ORG_A}`);
    await screen.findByRole("heading", { name: "Settings" });
    typeInto("Name", "x");
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Use 3 to 100 characters.")).toBeTruthy();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("renders the description as plain text", async () => {
    const hostile = "<img src=x onerror=alert(1)>";
    when("GET", `/organizations/${ORG_A}`, () =>
      json(org({ description: hostile, is_owner: false })),
    );
    const { container } = renderApp(`/organizations/${ORG_A}`);
    await screen.findByText(hostile);
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("platform review screen (/platform/organizations)", () => {
  function list(items: PlatformOrganization[]) {
    when("GET", "/platform/organizations", (req) => {
      const status = new URLSearchParams(req.search).get("status");
      return json(status ? items.filter((i) => i.status === status) : items);
    });
  }

  it("shows loading, then rows with the decisions allowed for each status", async () => {
    list([
      platformOrg({ id: ORG_A, name: "Pending Org", status: "pending" }),
      platformOrg({ id: ORG_B, name: "Approved Org", slug: "approved-org", status: "approved" }),
      platformOrg({
        id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        name: "Suspended Org",
        slug: "suspended-org",
        status: "suspended",
        status_reason: "Late",
      }),
      platformOrg({
        id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
        name: "Rejected Org",
        slug: "rejected-org",
        status: "rejected",
        status_reason: "No",
      }),
    ]);
    renderApp("/platform/organizations");
    expect(await screen.findByText("Loading organizations...")).toBeTruthy();
    await screen.findByRole("button", { name: "Approve Pending Org" });
    // The queue opens on pending organizations.
    expect(screen.queryByRole("button", { name: "Suspend Approved Org" })).toBeNull();
    await choose("Status", "All statuses");
    await screen.findByRole("button", { name: "Suspend Approved Org" });
    expect(screen.getByRole("button", { name: "Reject Pending Org" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Suspend Pending Org" })).toBeNull();
    expect(screen.getByRole("button", { name: "Suspend Approved Org" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve Approved Org" })).toBeNull();
    expect(screen.getByRole("button", { name: "Reinstate Suspended Org" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Rejected Org/ })).toBeNull(); // terminal status
  });

  it("shows an empty state", async () => {
    list([]);
    renderApp("/platform/organizations");
    const empty = await screen.findByTestId("empty-state");
    expect(empty.textContent).toBe("No pending organizations.");
  });

  it("shows an error state and retries", async () => {
    let failing = true;
    when("GET", "/platform/organizations", () =>
      failing ? envelope("internal_error", "An unexpected error occurred.", 500) : json([]),
    );
    renderApp("/platform/organizations");
    await screen.findByText("Could not load organizations");
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByTestId("empty-state");
  });

  it("shows the permission-denied state on 403 forbidden", async () => {
    when("GET", "/platform/organizations", () => envelope("forbidden", "Access denied.", 403));
    renderApp("/platform/organizations");
    const denied = await screen.findByTestId("permission-denied");
    expect(denied.textContent).toContain("Only Platform Administrators");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("filters by status through the query string", async () => {
    list([
      platformOrg({ id: ORG_A, name: "Pending Org" }),
      platformOrg({ id: ORG_B, name: "Approved Org", slug: "approved-org", status: "approved" }),
    ]);
    renderApp("/platform/organizations");
    await screen.findByText("Pending Org");
    await choose("Status", "Approved");
    await waitFor(() => expect(screen.queryByText("Pending Org")).toBeNull());
    expect(
      calls.some((c) => c.path === "/platform/organizations" && c.search === "?status=approved"),
    ).toBe(true);
  });

  it("approves without a reason, then removes it from the waiting list", async () => {
    let items = [platformOrg({ id: ORG_A, name: "Pending Org" })];
    when("GET", "/platform/organizations", (req) => {
      const status = new URLSearchParams(req.search).get("status");
      return json(status ? items.filter((i) => i.status === status) : items);
    });
    when("POST", `/platform/organizations/${ORG_A}/decision`, () => {
      items = [platformOrg({ id: ORG_A, name: "Pending Org", status: "approved" })];
      return json(items[0]);
    });
    renderApp("/platform/organizations");
    fireEvent.click(await screen.findByRole("button", { name: "Approve Pending Org" }));
    await screen.findByTestId("empty-state");
    expect(screen.queryByText("Pending Org")).toBeNull();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "approve" });
  });

  it("requires a reason before reject and sends the trimmed reason", async () => {
    list([platformOrg({ id: ORG_A, name: "Pending Org" })]);
    when("POST", `/platform/organizations/${ORG_A}/decision`, () =>
      json(platformOrg({ status: "rejected", status_reason: "Incomplete" })),
    );
    renderApp("/platform/organizations");
    fireEvent.click(await screen.findByRole("button", { name: "Reject Pending Org" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(await within(dialog).findByText("Enter a reason.")).toBeTruthy();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "   " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(await within(dialog).findByText("Enter a reason.")).toBeTruthy();

    fireEvent.change(within(dialog).getByLabelText("Reason"), {
      target: { value: "  Incomplete  " },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      decision: "reject",
      reason: "Incomplete",
    });
  });

  it("cancels the reason dialog without sending anything", async () => {
    list([platformOrg({ id: ORG_B, name: "Approved Org", status: "approved" })]);
    renderApp("/platform/organizations");
    await choose("Status", "Approved");
    fireEvent.click(await screen.findByRole("button", { name: "Suspend Approved Org" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("disables the decision buttons while a decision is pending", async () => {
    list([platformOrg({ id: ORG_A, name: "Pending Org" })]);
    let finish: (r: Response) => void = () => undefined;
    when(
      "POST",
      `/platform/organizations/${ORG_A}/decision`,
      () => new Promise<Response>((r) => (finish = r)),
    );
    renderApp("/platform/organizations");
    fireEvent.click(await screen.findByRole("button", { name: "Approve Pending Org" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Reject Pending Org" }) as HTMLButtonElement).disabled,
      ).toBe(true),
    );
    expect(
      (screen.getByRole("button", { name: "Approve Pending Org" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    finish(json(platformOrg({ status: "approved" })));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "Reject Pending Org" }) as HTMLButtonElement | null)
          ?.disabled ?? false,
      ).toBe(false),
    );
  });

  it("shows a message and refreshes the list on 409 invalid_transition", async () => {
    let items = [platformOrg({ id: ORG_A, name: "Pending Org" })];
    when("GET", "/platform/organizations", () => json(items));
    when("POST", `/platform/organizations/${ORG_A}/decision`, () => {
      items = [platformOrg({ id: ORG_A, name: "Pending Org", status: "approved" })]; // another admin won
      return envelope(
        "invalid_transition",
        "That decision is not allowed in the current status.",
        409,
      );
    });
    renderApp("/platform/organizations");
    fireEvent.click(await screen.findByRole("button", { name: "Approve Pending Org" }));
    const message = await screen.findByTestId("action-error");
    expect(message.textContent).toContain(
      "Pending Org is no longer in a state that allows this decision",
    );
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Approve Pending Org" })).toBeNull(),
    );
  });

  it("shows a permission message when a decision returns 403", async () => {
    list([platformOrg({ id: ORG_A, name: "Pending Org" })]);
    when("POST", `/platform/organizations/${ORG_A}/decision`, () =>
      envelope("forbidden", "Access denied.", 403),
    );
    renderApp("/platform/organizations");
    fireEvent.click(await screen.findByRole("button", { name: "Approve Pending Org" }));
    expect((await screen.findByTestId("action-error")).textContent).toContain(
      "do not have permission",
    );
  });

  it("renders organization names and reasons as plain text", async () => {
    const hostile = '<img src=x onerror="alert(1)">';
    list([
      platformOrg({ name: hostile, status: "suspended", status_reason: "<script>x</script>" }),
    ]);
    const { container } = renderApp("/platform/organizations");
    await choose("Status", "All statuses");
    await screen.findByText(hostile);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("has no axe violations", async () => {
    list([
      platformOrg({ id: ORG_A, name: "Pending Org" }),
      platformOrg({ id: ORG_B, name: "Approved Org", slug: "approved-org", status: "approved" }),
    ]);
    renderApp("/platform/organizations");
    await screen.findByText("Pending Org");
    const results = await axe(document.body);
    expect(results.violations).toEqual([]);
  });
});

describe("header navigation and organization switcher", () => {
  beforeEach(() => {
    myOrganizations = {
      is_platform_admin: false,
      items: [
        {
          id: ORG_A,
          slug: "alpha-org",
          name: "Alpha Organization",
          status: "approved",
          is_owner: true,
        },
        {
          id: ORG_B,
          slug: "beta-org",
          name: "Beta Organization",
          status: "pending",
          is_owner: false,
        },
      ],
    };
    when("GET", `/organizations/${ORG_A}`, () => json(org()));
    when("GET", `/organizations/${ORG_B}`, () =>
      json(org({ id: ORG_B, name: "Beta Organization", status: "pending", is_owner: false })),
    );
  });

  it("shows the review link only to Platform Administrators", async () => {
    renderApp("/organizations");
    await screen.findByRole("link", { name: "Alpha Organization" });
    expect(screen.queryByRole("link", { name: "Review organizations" })).toBeNull();
    emit("SIGNED_OUT", null);

    myOrganizations = { ...myOrganizations, is_platform_admin: true };
    queryClient.clear();
    renderApp("/organizations");
    expect(await screen.findByRole("link", { name: "Review organizations" })).toBeTruthy();
  });

  it("lists organizations with their status in the switcher", async () => {
    renderApp("/organizations");
    await screen.findByRole("link", { name: "Alpha Organization" });
    const trigger = await screen.findByRole("combobox", { name: "Switch organization" });
    fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false, pointerType: "mouse" });
    expect(
      await screen.findByRole("option", { name: "Alpha Organization (Approved)" }),
    ).toBeTruthy();
    expect(screen.getByRole("option", { name: "Beta Organization (Pending review)" })).toBeTruthy();
  });

  it("falls back to the stored organization, then to the first one", async () => {
    writeStored(USER_ID, ORG_B);
    renderApp("/organizations");
    const trigger = await screen.findByRole("combobox", { name: "Switch organization" });
    await waitFor(() => expect(trigger.textContent).toContain("Beta Organization"));
  });

  it("uses the first organization when the stored ID is not listed", async () => {
    writeStored(USER_ID, "99999999-9999-4999-8999-999999999999");
    renderApp("/organizations");
    const trigger = await screen.findByRole("combobox", { name: "Switch organization" });
    await waitFor(() => expect(trigger.textContent).toContain("Alpha Organization"));
  });

  it("navigates by ID, stores the choice, and drops cached data of the previous organization", async () => {
    writeStored(USER_ID, ORG_A);
    renderApp("/organizations");
    await screen.findByRole("combobox", { name: "Switch organization" });
    queryClient.setQueryData(["organizations", ORG_A], org());
    queryClient.setQueryData(["organizations", ORG_A, "members"], [{ id: "m1" }]);
    queryClient.setQueryData(["organizations", ORG_B], org({ id: ORG_B }));

    await choose("Switch organization", "Beta Organization (Pending review)");

    await waitFor(() => expect(router.state.location.pathname).toBe(`/organizations/${ORG_B}`));
    expect(readStored(USER_ID)).toBe(ORG_B);
    expect(queryClient.getQueryData(["organizations", ORG_A])).toBeUndefined();
    expect(queryClient.getQueryData(["organizations", ORG_A, "members"])).toBeUndefined();
    expect(queryClient.getQueryData(["organizations", "mine"])).toBeTruthy(); // the list is kept
  });

  it("shows nothing in the switcher for a user without organizations", async () => {
    myOrganizations = { items: [], is_platform_admin: false };
    renderApp("/organizations");
    await screen.findByTestId("organizations-empty");
    expect(screen.queryByRole("combobox", { name: "Switch organization" })).toBeNull();
  });
});

describe("session changes clear organization state (Requirement 14.8)", () => {
  async function loaded() {
    myOrganizations = {
      is_platform_admin: false,
      items: [
        {
          id: ORG_A,
          slug: "alpha-org",
          name: "Alpha Organization",
          status: "approved",
          is_owner: true,
        },
      ],
    };
    writeStored(USER_ID, ORG_A);
    renderApp("/organizations");
    await screen.findByRole("link", { name: "Alpha Organization" });
    queryClient.setQueryData(["organizations", ORG_A], org());
  }

  it("clears the query cache and the stored organization on sign-out", async () => {
    await loaded();
    emit("SIGNED_OUT", null);
    expect(queryClient.getQueryData(["organizations", ORG_A])).toBeUndefined();
    expect(queryClient.getQueryData(["organizations", "mine"])).toBeUndefined();
    expect(readStored(USER_ID)).toBeNull();
  });

  it("clears the query cache when a different user signs in", async () => {
    await loaded();
    emit("SIGNED_IN", makeSession(OTHER_USER_ID));
    expect(queryClient.getQueryData(["organizations", ORG_A])).toBeUndefined();
    expect(readStored(USER_ID)).toBeNull();
  });

  it("keeps the cache when the same user's session is refreshed", async () => {
    await loaded();
    emit("TOKEN_REFRESHED", makeSession(USER_ID));
    expect(queryClient.getQueryData(["organizations", ORG_A])).toBeTruthy();
    expect(readStored(USER_ID)).toBe(ORG_A);
  });
});

describe("unauthenticated access", () => {
  it.each([
    "/organizations",
    "/organizations/new",
    `/organizations/${ORG_A}`,
    "/platform/organizations",
  ])("redirects %s to sign-in without calling the API", async (path) => {
    renderApp(path, null);
    await waitFor(() => expect(router.state.location.pathname).toBe("/sign-in"));
    expect(router.state.location.search).toContain("next=");
    expect(calls).toEqual([]);
  });
});

describe("terminology", () => {
  const sources = import.meta.glob(
    ["/src/**/*.{ts,tsx}", "!/src/**/*.test.{ts,tsx}", "!/src/demo/**"],
    {
      query: "?raw",
      import: "default",
      eager: true,
    },
  ) as Record<string, string>;

  it("never says society or club in the application source (organizations only)", () => {
    const files = Object.entries(sources);
    expect(files.length).toBeGreaterThan(30);
    for (const [file, text] of files) {
      expect(
        /\b(society|societies|club|clubs)\b/i.test(text),
        `${file} uses a university-specific word`,
      ).toBe(false);
    }
  });

  it("never calls the cashbook figure a bank balance", () => {
    for (const [file, text] of Object.entries(sources)) {
      expect(/bank balance/i.test(text), file).toBe(false);
    }
  });
});
