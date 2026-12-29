import { createHmac, randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";

import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";

// Critical flow for 04-organization-tenancy:
//   sign up, create an organization, a Platform Administrator approves it, a second user cannot access it.
//
// Two modes share one flow.
//   Default: the Supabase Auth boundary AND the Joro API are mocked with page.route. The API mock is a small
//   stateful fake that applies the same membership rules as the Backend. It proves the screens and
//   the flow, not the Backend. It runs in `npm run test:e2e` with no services.
//   JORO_E2E_REAL_API=1 (see playwright.integration.config.ts): only Supabase Auth is mocked. The browser talks to
//   the real FastAPI application on a separate test database, using HS256 tokens signed with a test secret.
//   The second user's isolation is then also checked with direct API requests.
// No real credentials or hosted services are used in either mode.

const REAL = process.env.JORO_E2E_REAL_API === "1";
const API = process.env.JORO_E2E_API_URL ?? "http://localhost:8010";
const AUTH_URL = "http://localhost:54321"; // issuer base the Backend is configured with in real mode
const JWT_SECRET =
  process.env.JORO_E2E_JWT_SECRET ?? "e2e-only-secret-with-enough-length-0123456789-abcdef"; // gitleaks:allow test-only HS256 key
const PASSWORD = "correct horse battery";
const CATEGORY_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

const CORS_HEADERS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*",
  "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
  "access-control-expose-headers": "Retry-After",
};

type TestUser = { id: string; email: string };

function newUser(): TestUser {
  const id = randomUUID();
  return { id, email: `${id}@example.test` };
}

function b64(value: object | Buffer): string {
  return Buffer.from(Buffer.isBuffer(value) ? value : JSON.stringify(value)).toString("base64url");
}

/** HS256 access token. In real mode the Backend verifies it with the same test secret. */
function accessToken(user: TestUser): string {
  const now = Math.floor(Date.now() / 1000);
  const head = b64({ alg: "HS256", typ: "JWT" });
  const body = b64({
    iss: `${AUTH_URL}/auth/v1`,
    aud: "authenticated",
    sub: user.id,
    role: "authenticated",
    email: user.email,
    iat: now,
    exp: now + 3600,
  });
  const signature = createHmac("sha256", JWT_SECRET).update(`${head}.${body}`).digest();
  return `${head}.${body}.${b64(signature)}`;
}

function subOf(authorization: string | undefined): string | null {
  const token = authorization?.replace(/^Bearer /, "");
  const payload = token?.split(".")[1];
  if (!payload) return null;
  try {
    return (
      (JSON.parse(Buffer.from(payload, "base64url").toString()) as { sub?: string }).sub ?? null
    );
  } catch {
    return null;
  }
}

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    headers: CORS_HEADERS,
    body: JSON.stringify(body),
  });
}

/** Mocks only the Supabase Auth boundary. Sign-up returns no session, sign-in returns a signed token. */
async function mockAuth(page: Page, users: TestUser[]) {
  const byEmail = new Map(users.map((u) => [u.email, u]));
  await page.route("**/auth/v1/**", async (route) => {
    const request = route.request();
    if (request.method() === "OPTIONS")
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    const path = new URL(request.url()).pathname;
    const body = (request.postDataJSON() ?? {}) as { email?: string };
    const user = body.email ? byEmail.get(body.email) : undefined;
    const authUser = (u: TestUser, confirmed: boolean) => ({
      id: u.id,
      aud: "authenticated",
      role: "authenticated",
      email: u.email,
      email_confirmed_at: confirmed ? "2025-01-01T00:00:00Z" : null,
      app_metadata: {},
      user_metadata: {},
      created_at: "2025-01-01T00:00:00Z",
    });
    if (path.endsWith("/auth/v1/signup") && user) return json(route, 200, authUser(user, false));
    if (path.endsWith("/auth/v1/token") && user) {
      return json(route, 200, {
        access_token: accessToken(user),
        refresh_token: `development-simulation-${user.id}`,
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: authUser(user, true),
      });
    }
    if (path.endsWith("/auth/v1/logout"))
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    return json(route, 404, { code: "not_found", message: "not mocked" });
  });
}

// ---------------------------------------------------------------------------------------------
// Fake Joro API used in the default mode only. It mirrors the Backend rules the UI depends on.

type FakeOrg = {
  id: string;
  slug: string;
  name: string;
  description: string;
  currency: string;
  status: "pending" | "approved" | "rejected" | "suspended";
  status_reason: string | null;
  created_by: string;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
  members: Set<string>;
};

class FakeApi {
  orgs = new Map<string, FakeOrg>();
  constructor(private admins: Set<string>) {}

  seed(owner: TestUser, name: string, status: FakeOrg["status"] = "approved"): FakeOrg {
    const org: FakeOrg = {
      id: randomUUID(),
      slug: `seed-${randomUUID().slice(0, 8)}`,
      name,
      description: "",
      currency: "PKR",
      status,
      status_reason: null,
      created_by: owner.id,
      decided_by: null,
      decided_at: null,
      created_at: new Date().toISOString(),
      members: new Set([owner.id]),
    };
    this.orgs.set(org.id, org);
    return org;
  }

  private model(org: FakeOrg, caller: string) {
    const owner = org.created_by === caller;
    return {
      id: org.id,
      slug: org.slug,
      name: org.name,
      description: org.description,
      category_code: "community",
      category_label: "Community",
      logo_path: null,
      currency: org.currency,
      status: org.status,
      is_owner: owner,
      created_at: org.created_at,
      updated_at: org.created_at,
      ...(owner ? { status_reason: org.status_reason } : {}),
    };
  }

  async install(page: Page) {
    await page.route("**/api/v1/**", async (route) => {
      const request = route.request();
      if (request.method() === "OPTIONS")
        return route.fulfill({ status: 204, headers: CORS_HEADERS });
      const url = new URL(request.url());
      const path = url.pathname.replace(/^\/api\/v1/, "");
      const caller = subOf(request.headers()["authorization"]);
      const error = (status: number, code: string) =>
        json(route, status, { error: { code, message: code, request_id: "e2e" } });
      if (!caller) return error(401, "unauthenticated");
      const isAdmin = this.admins.has(caller);
      const method = request.method();

      if (path === "/me") {
        return json(route, 200, {
          id: caller,
          email: `${caller}@example.test`,
          email_verified: true,
          display_name: isAdmin ? "E2E Administrator" : "E2E User",
          deactivation_requested: false,
          created_at: "2025-01-01T00:00:00Z",
        });
      }
      if (path === "/me/organizations") {
        const items = [...this.orgs.values()]
          .filter((o) => o.members.has(caller))
          .map((o) => ({
            id: o.id,
            slug: o.slug,
            name: o.name,
            status: o.status,
            is_owner: o.created_by === caller,
          }));
        return json(route, 200, { items, is_platform_admin: isAdmin });
      }
      if (path === "/organization-categories") {
        return json(route, 200, [{ id: CATEGORY_ID, code: "community", label: "Community" }]);
      }
      if (path === "/organizations" && method === "POST") {
        const body = request.postDataJSON() as {
          name: string;
          slug: string;
          description: string;
          currency: string;
        };
        if ([...this.orgs.values()].some((o) => o.slug === body.slug.toLowerCase()))
          return error(409, "slug_taken");
        const org = this.seed({ id: caller, email: "" }, body.name, "pending");
        org.slug = body.slug;
        org.description = body.description;
        org.currency = body.currency;
        return json(route, 201, this.model(org, caller));
      }
      const detail = path.match(/^\/organizations\/([^/]+)$/);
      if (detail && method === "GET") {
        const org = this.orgs.get(detail[1] ?? "");
        // One 404 for unknown IDs and for organizations the caller does not belong to.
        return org?.members.has(caller)
          ? json(route, 200, this.model(org, caller))
          : error(404, "not_found");
      }
      if (path === "/platform/organizations" && method === "GET") {
        if (!isAdmin) return error(403, "forbidden");
        const status = url.searchParams.get("status");
        const list = [...this.orgs.values()]
          .filter((o) => !status || o.status === status)
          .map((o) => ({
            ...this.model(o, caller),
            is_owner: undefined,
            status_reason: o.status_reason,
            created_by: o.created_by,
            decided_by: o.decided_by,
            decided_at: o.decided_at,
          }));
        return json(route, 200, list);
      }
      const decision = path.match(/^\/platform\/organizations\/([^/]+)\/decision$/);
      if (decision && method === "POST") {
        if (!isAdmin) return error(403, "forbidden");
        const org = this.orgs.get(decision[1] ?? "");
        if (!org) return error(404, "not_found");
        const body = request.postDataJSON() as { decision: string; reason?: string };
        const next = (
          {
            approve: ["pending", "approved"],
            reject: ["pending", "rejected"],
            suspend: ["approved", "suspended"],
            reinstate: ["suspended", "approved"],
          } as const
        )[body.decision as "approve"];
        if (!next || org.status !== next[0]) return error(409, "invalid_transition");
        org.status = next[1];
        org.status_reason = body.reason ?? null;
        org.decided_by = caller;
        org.decided_at = new Date().toISOString();
        return json(route, 200, {
          ...this.model(org, caller),
          is_owner: undefined,
          created_by: org.created_by,
          decided_by: caller,
          decided_at: org.decided_at,
        });
      }
      return error(404, "not_found");
    });
  }
}

// ---------------------------------------------------------------------------------------------

async function signUp(page: Page, user: TestUser) {
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Check your email" })).toBeVisible();
}

async function signIn(page: Page, user: TestUser) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/profile$/);
}

async function signOut(page: Page) {
  // Below 768 px the navigation and "Sign out" sit behind the "Menu" button (spec 05b, Requirement 4.4).
  const menu = page.getByRole("button", { name: "Menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  // An explicit sign-out lands on a clean sign-in page, without a `next` path (spec 05b, Requirement 7).
  await expect(page).toHaveURL(/\/sign-in$/);
}

function seedDatabase(users: TestUser[], admins: TestUser[]) {
  const python = process.env.JORO_E2E_PYTHON ?? "python";
  const args = ["scripts/seed_e2e_users.py"];
  for (const u of users) args.push("--user", u.id);
  for (const a of admins) args.push("--admin", a.id);
  execFileSync(python, args, { cwd: "../backend", stdio: "pipe" });
}

async function api(
  request: APIRequestContext,
  method: string,
  path: string,
  user: TestUser | null,
  data?: unknown,
) {
  const response = await request.fetch(`${API}/api/v1${path}`, {
    method,
    headers: user ? { Authorization: `Bearer ${accessToken(user)}` } : {},
    data: data as object | undefined,
  });
  const body = (await response.json()) as { error?: { code: string; message: string } } & Record<
    string,
    unknown
  >;
  return { status: response.status(), body, headerNames: Object.keys(response.headers()).sort() };
}

test.describe(
  REAL
    ? "organization tenancy flow (real Backend, test database)"
    : "organization tenancy flow (mocked API boundary)",
  () => {
    test("sign up, create organization, administrator approves, second user cannot access it", async ({
      page,
      request,
    }) => {
      const owner = newUser();
      const outsider = newUser();
      const admin = newUser();
      const everyone = [owner, outsider, admin];
      const orgName = `E2E Chess Circle ${randomUUID().slice(0, 6)}`;
      const slug = `e2e-${randomUUID().slice(0, 12)}`;

      await mockAuth(page, everyone);
      if (REAL) {
        seedDatabase([owner, outsider], [admin]);
      } else {
        await new FakeApi(new Set([admin.id])).install(page);
      }

      // 1. Sign up and sign in as the future owner.
      await signUp(page, owner);
      await signIn(page, owner);

      // 2. Create an organization.
      await page.getByRole("link", { name: "My organizations" }).click();
      await expect(page.getByTestId("organizations-empty")).toBeVisible();
      await page.getByRole("link", { name: "Apply for an organization" }).click();
      await page.getByRole("button", { name: "Next" }).click();
      await page.getByLabel("Name").fill(orgName);
      await page.getByLabel("Slug").fill(slug);
      await page.getByRole("combobox", { name: "Category" }).click();
      await page.getByRole("option", { name: "Community" }).click();
      await page.getByLabel("Description").fill("We play chess every week.");
      await page.getByRole("button", { name: "Review application" }).click();
      await page.getByRole("button", { name: "Submit application" }).click();

      const confirmation = page.getByTestId("application-submitted");
      await expect(confirmation).toContainText("Application pending review");
      const href = await confirmation
        .getByRole("link", { name: "View application" })
        .getAttribute("href");
      const orgId = href?.split("/").pop() ?? "";
      expect(orgId).toMatch(/^[0-9a-f-]{36}$/);

      // The owner sees the pending status screen, and no workspace.
      await confirmation.getByRole("link", { name: "View application" }).click();
      await expect(page.getByText("Application under review")).toBeVisible();
      await expect(page.getByRole("button", { name: "Save settings" })).toHaveCount(0);
      await signOut(page);

      // 3. The Platform Administrator approves it.
      await signIn(page, admin);
      await page.getByRole("link", { name: "Review organizations" }).click();
      await expect(
        page.getByRole("heading", { level: 1, name: "Organizations waiting for approval" }),
      ).toBeVisible();
      const row = page.getByRole("row", { name: new RegExp(orgName) });
      await expect(row).toContainText("Pending");
      await page.getByRole("button", { name: `Approve ${orgName}` }).click();
      // The queue lists pending organizations only, so the approved one leaves it.
      await expect(row).toHaveCount(0);
      await signOut(page);

      // 4. The owner now has the workspace.
      await signIn(page, owner);
      await page.getByRole("link", { name: "My organizations" }).click();
      await expect(page.getByText("Approved · Owner")).toBeVisible();
      await page.getByRole("link", { name: orgName }).click();
      await expect(page.getByRole("heading", { level: 1, name: orgName })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
      await signOut(page);

      // 5. A second user cannot see or reach it.
      await signUp(page, outsider);
      await signIn(page, outsider);
      await page.getByRole("link", { name: "My organizations" }).click();
      await expect(page.getByTestId("organizations-empty")).toBeVisible();
      await expect(page.getByRole("combobox", { name: "Switch organization" })).toHaveCount(0);

      await page.goto(`/organizations/${orgId}`);
      await expect(page.getByTestId("organization-not-found")).toBeVisible();
      await expect(page.locator("body")).not.toContainText(orgName);
      await expect(page.getByRole("heading", { name: "Settings" })).toHaveCount(0);

      await page.goto("/platform/organizations");
      await expect(page.getByTestId("permission-denied")).toBeVisible();
      await expect(page.locator("body")).not.toContainText(orgName);

      if (REAL) {
        // Direct API checks against the real Backend and database.
        const foreign = await api(request, "GET", `/organizations/${orgId}`, outsider);
        const unknown = await api(request, "GET", `/organizations/${randomUUID()}`, outsider);
        expect(foreign.status).toBe(404);
        expect(foreign.body.error?.code).toBe("not_found");
        expect(foreign.body.error?.message).toBe(unknown.body.error?.message); // identical to an unknown ID
        expect(foreign.headerNames).toEqual(unknown.headerNames);
        expect(JSON.stringify(foreign.body)).not.toContain(orgName);
        expect(
          (
            await api(request, "PATCH", `/organizations/${orgId}`, outsider, {
              name: "Hijacked Name",
            })
          ).status,
        ).toBe(404);
        expect(
          (
            await api(request, "POST", `/platform/organizations/${orgId}/decision`, outsider, {
              decision: "suspend",
              reason: "no",
            })
          ).status,
        ).toBe(403);
        expect((await api(request, "GET", `/organizations/${orgId}`, null)).status).toBe(401);
        expect((await api(request, "GET", `/organizations/${orgId}`, owner)).status).toBe(200);
        const publicView = await api(request, "GET", `/public/organizations/${slug}`, null);
        expect(publicView.status).toBe(200);
        expect(Object.keys(publicView.body).sort()).toEqual([
          "category_code",
          "category_label",
          "description",
          "logo_path",
          "name",
          "slug",
        ]);
      }
    });
  },
);

test.describe("320 px viewport", () => {
  test.skip(REAL, "Layout checks use the mocked API boundary.");
  test.use({ viewport: { width: 320, height: 640 } });

  test("application form, organization list with switcher, and review table have no horizontal scroll", async ({
    page,
  }) => {
    const member = newUser();
    const admin = newUser();
    await mockAuth(page, [member, admin]);
    const fake = new FakeApi(new Set([admin.id]));
    fake.seed(member, "A Rather Long Organization Name That Must Wrap Inside A Narrow Screen");
    fake.seed(member, "Second Organization", "pending");
    await fake.install(page);

    // A string expression keeps this file free of DOM typings (e2e is type-checked without the dom lib).
    const overflow = () =>
      page.evaluate<{ scrollWidth: number; clientWidth: number }>(
        "({ scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth })",
      );

    await signIn(page, member);
    await page.goto("/organizations");
    await expect(page.getByRole("combobox", { name: "Switch organization" })).toBeVisible();
    await expect(page.getByRole("link", { name: /A Rather Long/ })).toBeVisible();
    let size = await overflow();
    expect(size.scrollWidth).toBeLessThanOrEqual(size.clientWidth);

    await page.goto("/organizations/new");
    await expect(
      page.getByRole("heading", { level: 1, name: "Apply for an organization" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Next" }).click();
    await expect(page.getByLabel("Name")).toBeVisible();
    size = await overflow();
    expect(size.scrollWidth).toBeLessThanOrEqual(size.clientWidth);
    await signOut(page);

    await signIn(page, admin);
    await page.goto("/platform/organizations");
    await expect(
      page.getByRole("heading", { level: 1, name: "Organizations waiting for approval" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /Approve Second Organization/ })).toBeVisible();
    size = await overflow();
    expect(size.scrollWidth).toBeLessThanOrEqual(size.clientWidth);
  });
});
