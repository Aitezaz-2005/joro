import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RouterProvider } from "react-router";
import { axe } from "vitest-axe";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { configureApiFetch } from "@/lib/api/client";
import type { MyOrganizations } from "@/lib/api/organizations";
import type { Session } from "@/lib/auth/auth-client";
import { SessionProvider } from "@/lib/auth/session-store";
import { writeStored } from "@/lib/org/current-organization";
import { createQueryClient } from "@/lib/query-client";
import { createTestRouter } from "@/router";

const mocks = vi.hoisted(() => ({
  listeners: [] as Array<(event: string, session: unknown) => void>,
  getSession: vi.fn(),
  signOut: vi.fn(),
}));

vi.mock("@/lib/auth/auth-client", () => ({
  getSession: mocks.getSession,
  signOut: mocks.signOut,
  signIn: vi.fn(),
  signUp: vi.fn(),
  resendConfirmation: vi.fn(),
  requestPasswordReset: vi.fn(),
  updatePassword: vi.fn(),
  refreshSession: vi.fn(),
  onAuthStateChange: (cb: (event: string, session: Session | null) => void) => {
    const listener = cb as (event: string, session: unknown) => void;
    mocks.listeners.push(listener);
    return () => {
      mocks.listeners.splice(mocks.listeners.indexOf(listener), 1);
    };
  },
}));

const USER_ID = "11111111-1111-4111-8111-111111111111";
const ORG_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const ORG_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

const session = {
  access_token: "token",
  refresh_token: "refresh",
  expires_in: 3600,
  token_type: "bearer",
  user: {
    id: USER_ID,
    email: "member@example.test",
    email_confirmed_at: "2024-01-01T00:00:00Z",
    app_metadata: {},
    user_metadata: {},
    aud: "authenticated",
    created_at: "2024-01-01T00:00:00Z",
  },
} as Session;

function emit(event: string, next: Session | null) {
  act(() => {
    for (const listener of [...mocks.listeners]) listener(event, next);
  });
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

let queryClient: QueryClient;
let router: ReturnType<typeof createTestRouter>;
let mine: MyOrganizations;

function renderAt(path: string) {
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

beforeAll(() => {
  const proto = Element.prototype as unknown as Record<string, unknown>;
  proto.hasPointerCapture ??= () => false;
  proto.scrollIntoView ??= () => undefined;
});

beforeEach(() => {
  mocks.listeners.length = 0;
  mocks.getSession.mockReset();
  mocks.signOut.mockReset();
  mocks.signOut.mockImplementation(() => {
    emit("SIGNED_OUT", null);
    return Promise.resolve({ ok: true, data: undefined });
  });
  window.localStorage.clear();
  queryClient = createQueryClient();
  queryClient.setDefaultOptions({ queries: { retry: false } });
  mine = {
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
  configureApiFetch({
    apiBase: async () => "http://api.test/api/v1",
    getToken: async () => "token",
    refresh: async () => null,
    signOut: async () => undefined,
    fetch: (async (url: string) => {
      const path = new URL(url).pathname.replace(/^\/api\/v1/, "");
      if (path === "/me") {
        return json({
          id: USER_ID,
          email: "member@example.test",
          email_verified: true,
          display_name: "Sam Member",
          deactivation_requested: false,
          created_at: "2024-01-01T00:00:00Z",
        });
      }
      if (path === "/me/organizations") return json(mine);
      return json({ error: { code: "not_found", message: "Not found.", request_id: "r" } }, 404);
    }) as unknown as typeof fetch,
  });
});

afterEach(() => {
  configureApiFetch();
});

async function ready() {
  await screen.findByRole("heading", { level: 1, name: "Profile" });
  await waitFor(() =>
    expect(screen.getByTestId("header-display-name").textContent).toBe("Sam Member"),
  );
}

describe("App_Shell navigation", () => {
  it("shows each member link once, with Overview for the current organization", async () => {
    writeStored(USER_ID, ORG_B);
    renderAt("/profile");
    await ready();
    const nav = await screen.findByRole("navigation", { name: "Primary" });
    const overview = await within(nav).findByRole("link", { name: "Overview" });
    expect(overview.getAttribute("href")).toBe(`/organizations/${ORG_B}`);
    for (const name of ["Overview", "My organizations", "Profile"]) {
      expect(screen.getAllByRole("link", { name })).toHaveLength(1);
    }
    expect(screen.queryByRole("link", { name: "Review organizations" })).toBeNull();
    expect(screen.getAllByRole("combobox", { name: "Switch organization" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Sign out" })).toHaveLength(1);
  });

  it("links Members only when the current organization is approved", async () => {
    writeStored(USER_ID, ORG_A);
    renderAt("/profile");
    await ready();
    const members = await screen.findByRole("link", { name: "Team" });
    expect(members.getAttribute("href")).toBe(`/organizations/${ORG_A}/members`);
  });

  it("has no Members link when the current organization is not approved", async () => {
    writeStored(USER_ID, ORG_B);
    renderAt("/profile");
    await ready();
    await screen.findByRole("link", { name: "Overview" });
    expect(screen.queryByRole("link", { name: "Team" })).toBeNull();
  });

  it("adds the review link for a Platform Administrator", async () => {
    mine = { ...mine, is_platform_admin: true };
    renderAt("/profile");
    await ready();
    const review = await screen.findByRole("link", { name: "Review organizations" });
    expect(review.getAttribute("href")).toBe("/platform/organizations");
  });

  it("has no Overview link and no switcher without organizations", async () => {
    mine = { items: [], is_platform_admin: false };
    renderAt("/profile");
    await ready();
    expect(screen.queryByRole("link", { name: "Overview" })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Switch organization" })).toBeNull();
  });

  it("marks the current page with aria-current", async () => {
    renderAt("/profile");
    await ready();
    expect(screen.getByRole("link", { name: "Profile" }).getAttribute("aria-current")).toBe("page");
    expect(
      screen.getByRole("link", { name: "My organizations" }).getAttribute("aria-current"),
    ).toBeNull();
  });

  it("shows the display name initials", async () => {
    renderAt("/profile");
    await ready();
    expect(screen.getByText("SM").getAttribute("aria-hidden")).toBe("true");
  });

  it("collapses the navigation behind a Menu button on small screens, leaving the switcher outside", async () => {
    renderAt("/profile");
    await ready();
    const menu = screen.getByRole("button", { name: "Menu" });
    expect(menu.getAttribute("aria-expanded")).toBe("false");
    const panel = document.getElementById(menu.getAttribute("aria-controls") ?? "");
    expect(panel).toBeTruthy();
    expect(panel?.className).toContain("hidden");
    expect(panel?.className).toContain("md:flex");
    expect(within(panel as HTMLElement).getByRole("navigation", { name: "Primary" })).toBeTruthy();
    const switcher = await screen.findByRole("combobox", { name: "Switch organization" });
    expect(panel?.contains(switcher)).toBe(false);

    fireEvent.click(menu);
    expect(menu.getAttribute("aria-expanded")).toBe("true");
    expect(panel?.className).not.toMatch(/(^|\s)hidden(\s|$)/);

    // Following a link closes the menu again.
    fireEvent.click(within(panel as HTMLElement).getByRole("link", { name: "My organizations" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/organizations"));
    expect(screen.getByRole("button", { name: "Menu" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
  });

  it("has no axe violations", async () => {
    const { container } = renderAt("/profile");
    await ready();
    await screen.findByRole("combobox", { name: "Switch organization" });
    expect((await axe(container)).violations).toEqual([]);
  });
});

describe("sign-out destination (Requirement 7)", () => {
  it("an explicit sign-out lands on /sign-in without a next path", async () => {
    renderAt(`/organizations`);
    await screen.findByRole("heading", { level: 1, name: "Your organizations" });
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    expect(mocks.signOut).toHaveBeenCalledOnce();
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(router.state.location.search).toBe("");
  });

  it("a session loss keeps the next path so the user can return", async () => {
    renderAt("/profile");
    await ready();
    emit("SIGNED_OUT", null); // for example a failed token refresh
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(router.state.location.search).toBe("?next=%2Fprofile");
  });

  it("after an explicit sign-out, a later deep link still keeps its next path", async () => {
    renderAt("/profile");
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByRole("heading", { name: "Sign in to Joro" });
    expect(router.state.location.search).toBe("");
    act(() => void router.navigate(`/organizations/${ORG_A}`));
    // The route modules load lazily, so wait for the redirect itself.
    await waitFor(() =>
      expect(router.state.location.search).toBe(
        `?next=${encodeURIComponent(`/organizations/${ORG_A}`)}`,
      ),
    );
    expect(router.state.location.pathname).toBe("/sign-in");
  });
});
