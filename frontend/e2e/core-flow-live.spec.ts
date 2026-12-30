import { createHmac, randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";

import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";

// Critical flow for 09-core-flow-live, all on the real API:
//   society signup (guided form), Platform Administrator approval, create and publish an event,
//   an attendee registers with name and email only, the ticket is shown, Check-in Staff scans it,
//   a duplicate scan is rejected, and another society cannot see the registration.
//
// Needs the real FastAPI Backend and a separate PostgreSQL TEST database: it runs only in
// `npm run test:e2e:integration` (playwright.integration.config.ts). Only the Supabase Auth boundary
// is mocked, with HS256 tokens signed by a test-only key. No real credentials or hosted services.

const REAL = process.env.JORO_E2E_REAL_API === "1";
const API = process.env.JORO_E2E_API_URL ?? "http://localhost:8010";
const AUTH_URL = "http://localhost:54321";
const JWT_SECRET =
  process.env.JORO_E2E_JWT_SECRET ?? "e2e-only-secret-with-enough-length-0123456789-abcdef"; // gitleaks:allow test-only HS256 key
const PASSWORD = "correct horse battery";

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

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    headers: CORS_HEADERS,
    body: JSON.stringify(body),
  });
}

/** Mocks only the Supabase Auth boundary. Sign-up returns no session, sign-in a signed token. */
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
  const text = await response.text();
  let body: Record<string, unknown> = {};
  try {
    body = JSON.parse(text) as Record<string, unknown>;
  } catch {
    body = {};
  }
  return { status: response.status(), body, text };
}

async function signIn(page: Page, user: TestUser, next: string) {
  await page.goto(`/sign-in?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(new RegExp(`${next.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}$`));
}

async function signOut(page: Page) {
  const menu = page.getByRole("button", { name: "Menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
}

function localInput(offsetHours: number): string {
  const d = new Date(Date.now() + offsetHours * 3_600_000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

test.describe("core flow live (real Backend, test database)", () => {
  test.skip(!REAL, "Needs the real Backend. Run `npm run test:e2e:integration`.");

  test("signup, approval, publish, guest registers, ticket, staff scans, duplicate rejected, other society blind", async ({
    page,
    browser,
    request,
  }) => {
    const owner = newUser();
    const staff = newUser();
    const admin = newUser();
    const otherOwner = newUser();
    const tag = randomUUID().slice(0, 6);
    const orgName = `E2E Core Society ${tag}`;
    const slug = `e2e-core-${randomUUID().slice(0, 10)}`;
    const eventTitle = `E2E Core Night ${tag}`;
    const guestName = `Guest ${tag}`;
    const guestEmail = `guest-${tag}@example.test`;

    seedDatabase([owner, staff, otherOwner], [admin]);
    await mockAuth(page, [owner, staff, admin, otherOwner]);

    // 1. Society signup: sign up (check your email), then the guided register form.
    await page.goto("/sign-up");
    await page.getByLabel("Email").fill(owner.email);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Check your email" })).toBeVisible();

    await signIn(page, owner, "/organizations/new");
    await page.getByRole("button", { name: "Next" }).click();
    await page.getByLabel("Name").fill(orgName);
    await page.getByLabel("Slug").fill(slug);
    await page.getByRole("combobox", { name: "Category" }).click();
    await page.getByRole("option", { name: "Community" }).click();
    await page.getByLabel("Description").fill("End-to-end core flow society.");
    await page.getByRole("button", { name: "Review application" }).click();
    await page.getByRole("button", { name: "Submit application" }).click();
    const confirmation = page.getByTestId("application-submitted");
    await expect(confirmation).toContainText("Application pending review");
    const href = await confirmation
      .getByRole("link", { name: "View application" })
      .getAttribute("href");
    const orgId = href?.split("/").pop() ?? "";
    expect(orgId).toMatch(/^[0-9a-f-]{36}$/);
    await confirmation.getByRole("link", { name: "View application" }).click();
    await expect(page.getByText("Application under review")).toBeVisible();
    await signOut(page);

    // 2. The Platform Administrator approves it.
    await signIn(page, admin, "/platform/organizations");
    await page.getByRole("button", { name: `Approve ${orgName}` }).click();
    await expect(page.getByRole("row", { name: new RegExp(orgName) })).toHaveCount(0);
    await signOut(page);

    // 3. The owner creates and publishes a free event. The dashboard shows real numbers.
    await signIn(page, owner, `/organizations/${orgId}`);
    await expect(page.getByTestId("overview-numbers")).toContainText("Upcoming events");
    await expect(page.getByText("Demo data")).toHaveCount(0);
    await page.goto(`/organizations/${orgId}/events/new`);
    await page.getByLabel("Title").fill(eventTitle);
    await page.getByLabel("Starts", { exact: true }).fill(localInput(1));
    await page.getByLabel("Ends", { exact: true }).fill(localInput(4));
    await page.getByLabel("Location").fill("Main hall");
    await page.getByRole("button", { name: "Add ticket type" }).click();
    await page.getByLabel("Name", { exact: true }).fill("General");
    await page.getByLabel("Capacity").fill("10");
    await page.getByRole("button", { name: "Create event" }).click();
    await expect(page).toHaveURL(new RegExp(`/organizations/${orgId}/events$`));
    await page.getByRole("link", { name: eventTitle }).first().click();
    await expect(page).toHaveURL(new RegExp(`/organizations/${orgId}/events/[0-9a-f-]{36}$`));
    const eventId = page.url().split("/").pop() ?? "";
    await page.getByRole("button", { name: "Publish", exact: true }).click();
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "Publish", exact: true })
      .click();
    await expect(page.getByRole("button", { name: "Publish", exact: true })).toHaveCount(0);

    // 4. The owner invites Check-in Staff from the Team page. The link is shown once.
    await page.goto(`/organizations/${orgId}/members`);
    await expect(page.getByTestId("team-list")).toBeVisible();
    await page.getByLabel("Email").fill(staff.email);
    await page.getByLabel("Role").selectOption("check_in_staff");
    await page.getByRole("button", { name: "Create invitation link" }).click();
    const link = await page.getByLabel("Invitation link").inputValue();
    await expect(page.getByText(/Development simulation/)).toBeVisible();
    const inviteToken = link.split("#token=")[1] ?? "";
    expect(inviteToken).toMatch(/^[A-Za-z0-9_-]{43}$/);
    await signOut(page);

    // 5. An attendee with no account finds the event on Explore and registers.
    const guest = await browser.newContext();
    const guestPage = await guest.newPage();
    await guestPage.goto("/explore");
    await guestPage.getByLabel("Search").fill(eventTitle);
    await guestPage.getByRole("link", { name: `View ${eventTitle}` }).click();
    await guestPage.getByRole("link", { name: "Register" }).click();
    await guestPage.getByLabel("Name").fill(guestName);
    await guestPage.getByLabel("Email").fill(guestEmail);
    const registered = guestPage.waitForResponse(
      (r) =>
        r.request().method() === "POST" && r.url().endsWith(`/events/${eventId}/registrations`),
    );
    await guestPage.getByRole("button", { name: "Get my ticket" }).click();
    const created = (await (await registered).json()) as { ticket_token: string };
    expect(created.ticket_token).toMatch(/^[A-Za-z0-9_-]{43}$/);

    // 6. The ticket is shown from the private link (token in the fragment only).
    await expect(guestPage).toHaveURL(/\/tickets#/);
    await expect(guestPage.getByRole("heading", { name: eventTitle })).toBeVisible();
    await expect(guestPage.getByText(guestName)).toBeVisible();
    await expect(guestPage.locator("body")).not.toContainText(guestEmail);
    await guestPage.goto("/my-tickets");
    await expect(guestPage.getByTestId("my-tickets-list")).toContainText(eventTitle);

    // 7. The staff member accepts the invitation and scans the ticket. The duplicate is rejected.
    const staffContext = await browser.newContext();
    const staffPage = await staffContext.newPage();
    await mockAuth(staffPage, [owner, staff, admin, otherOwner]);
    const accepted = await api(request, "POST", "/invitations/accept", staff, {
      token: inviteToken,
    });
    expect(accepted.status).toBe(200);
    await signIn(staffPage, staff, `/organizations/${orgId}/events/${eventId}/attendance`);
    await staffPage.getByLabel("Ticket code").fill(created.ticket_token);
    await staffPage.getByRole("button", { name: "Check in", exact: true }).click();
    await expect(staffPage.getByTestId("scan-result-success")).toContainText("Checked in");
    await staffPage.getByLabel("Ticket code").fill(created.ticket_token);
    await staffPage.getByRole("button", { name: "Check in", exact: true }).click();
    await expect(staffPage.getByTestId("scan-result-ticket_already_used")).toBeVisible();
    // Check-in Staff cannot edit the event or reach the team page data.
    expect(
      (
        await api(request, "PATCH", `/organizations/${orgId}/events/${eventId}`, staff, {
          title: "Changed by staff",
        })
      ).status,
    ).toBe(403);
    expect((await api(request, "GET", `/organizations/${orgId}/memberships`, staff)).status).toBe(
      403,
    );

    // 8. Another society cannot see the registration.
    const otherCategory = await api(request, "GET", "/organization-categories", otherOwner);
    const categories = otherCategory.body as unknown as { id: string }[];
    const other = await api(request, "POST", "/organizations", otherOwner, {
      name: `E2E Other Society ${tag}`,
      slug: `e2e-other-${randomUUID().slice(0, 10)}`,
      category_id: categories[0]?.id,
      description: "Another society.",
      currency: "PKR",
    });
    const otherId = String(other.body.id);
    await api(request, "POST", `/platform/organizations/${otherId}/decision`, admin, {
      decision: "approve",
    });
    const foreignList = await api(
      request,
      "GET",
      `/organizations/${otherId}/events/${eventId}/registrations`,
      otherOwner,
    );
    const foreignDirect = await api(
      request,
      "GET",
      `/organizations/${orgId}/events/${eventId}/registrations`,
      otherOwner,
    );
    const foreignExport = await api(
      request,
      "GET",
      `/organizations/${orgId}/events/${eventId}/registrations/export`,
      otherOwner,
    );
    expect([foreignList.status, foreignDirect.status, foreignExport.status]).toEqual([
      404, 404, 404,
    ]);
    for (const r of [foreignList, foreignDirect, foreignExport]) {
      expect(r.text).not.toContain(guestName);
      expect(r.text).not.toContain(guestEmail);
    }

    // The owner's own registrations list does show the guest.
    const ownList = await api(
      request,
      "GET",
      `/organizations/${orgId}/events/${eventId}/registrations`,
      owner,
    );
    expect(ownList.text).toContain(guestName);

    await guest.close();
    await staffContext.close();
  });
});
