import { createHmac, randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";

import { expect, test, type APIRequestContext, type Page, type Route } from "@playwright/test";

// Critical flow for 06-events-registration-attendance:
//   an organization owner creates and publishes a free event, a member registers and sees the QR
//   ticket, the owner checks the member in, and a second scan of the same ticket is rejected.
//
// This flow needs the real FastAPI Backend and a separate PostgreSQL TEST database, so it runs only
// in the integration run (`npm run test:e2e:integration`, see playwright.integration.config.ts) and
// is skipped in the default `npm run test:e2e`. Only the Supabase Auth boundary is mocked, with
// HS256 tokens signed by a test-only key. No real credentials or hosted services are used.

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

/** Mocks only the Supabase Auth boundary. Sign-in returns a signed token. */
async function mockAuth(page: Page, users: TestUser[]) {
  const byEmail = new Map(users.map((u) => [u.email, u]));
  await page.route("**/auth/v1/**", async (route) => {
    const request = route.request();
    if (request.method() === "OPTIONS")
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    const path = new URL(request.url()).pathname;
    const body = (request.postDataJSON() ?? {}) as { email?: string };
    const user = body.email ? byEmail.get(body.email) : undefined;
    if (path.endsWith("/auth/v1/token") && user) {
      return json(route, 200, {
        access_token: accessToken(user),
        refresh_token: `development-simulation-${user.id}`,
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: {
          id: user.id,
          aud: "authenticated",
          role: "authenticated",
          email: user.email,
          email_confirmed_at: "2025-01-01T00:00:00Z",
          app_metadata: {},
          user_metadata: {},
          created_at: "2025-01-01T00:00:00Z",
        },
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

/** Direct API call used only to set up organization and membership state. */
async function api<T = Record<string, unknown>>(
  request: APIRequestContext,
  method: string,
  path: string,
  user: TestUser,
  data?: unknown,
): Promise<T> {
  const response = await request.fetch(`${API}/api/v1${path}`, {
    method,
    headers: { Authorization: `Bearer ${accessToken(user)}` },
    data: data as object | undefined,
  });
  expect(response.ok(), `${method} ${path} -> ${response.status()}`).toBe(true);
  return (await response.json()) as T;
}

async function signInTo(page: Page, user: TestUser, next: string) {
  await page.goto(`/sign-in?next=${encodeURIComponent(next)}`);
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(new RegExp(`${next.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}$`));
}

/** `YYYY-MM-DDTHH:mm` in the browser's local time, which is the same machine as this process. */
function localInput(offsetHours: number): string {
  const d = new Date(Date.now() + offsetHours * 3_600_000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

test.describe("events, registration, and attendance flow (real Backend, test database)", () => {
  test.skip(!REAL, "Needs the real Backend. Run `npm run test:e2e:integration`.");

  test("create and publish an event, register a member, show the QR ticket, check in, reject a duplicate scan", async ({
    page,
    browser,
    request,
  }) => {
    const owner = newUser();
    const member = newUser();
    const admin = newUser();
    const orgName = `E2E Events Circle ${randomUUID().slice(0, 6)}`;
    const slug = `e2e-${randomUUID().slice(0, 12)}`;
    const eventTitle = `E2E Workshop ${randomUUID().slice(0, 6)}`;

    seedDatabase([owner, member], [admin]);

    // Setup through the API: an approved organization and an approved member.
    const categories = await api<{ id: string }[]>(
      request,
      "GET",
      "/organization-categories",
      owner,
    );
    const org = await api<{ id: string }>(request, "POST", "/organizations", owner, {
      name: orgName,
      slug,
      category_id: categories[0]?.id,
      description: "Events end-to-end test organization.",
      currency: "PKR",
    });
    await api(request, "POST", `/platform/organizations/${org.id}/decision`, admin, {
      decision: "approve",
    });
    const application = await api<{ id: string }>(
      request,
      "POST",
      "/membership-applications",
      member,
      { slug },
    );
    await api(
      request,
      "POST",
      `/organizations/${org.id}/memberships/${application.id}/decision`,
      owner,
      { decision: "approve" },
    );

    // 1. The owner creates the event with one free ticket type.
    await mockAuth(page, [owner, member, admin]);
    await signInTo(page, owner, `/organizations/${org.id}/events/new`);
    await page.getByLabel("Title").fill(eventTitle);
    await page.getByLabel("Starts", { exact: true }).fill(localInput(3));
    await page.getByLabel("Ends", { exact: true }).fill(localInput(5));
    await page.getByLabel("Location").fill("Main hall");
    await page.getByRole("button", { name: "Add ticket type" }).click();
    await page.getByLabel("Name", { exact: true }).fill("General");
    await page.getByLabel("Capacity").fill("10");
    await page.getByRole("button", { name: "Create event" }).click();
    await expect(page).toHaveURL(new RegExp(`/organizations/${org.id}/events/[0-9a-f-]{36}$`));
    const eventId = page.url().split("/").pop() ?? "";
    await expect(page.getByRole("heading", { level: 1, name: eventTitle })).toBeVisible();
    await expect(page.getByTestId("ticket-types")).toContainText("General");

    // 2. The owner publishes it.
    await page.getByRole("button", { name: "Publish", exact: true }).click();
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "Publish", exact: true })
      .click();
    await expect(page.getByRole("button", { name: "Publish", exact: true })).toHaveCount(0);

    // 3. The member registers on the public event page and sees the QR ticket.
    const memberContext = await browser.newContext();
    const memberPage = await memberContext.newPage();
    await mockAuth(memberPage, [owner, member, admin]);
    await signInTo(memberPage, member, `/public/${slug}/events/${eventId}`);
    await expect(memberPage.getByRole("heading", { level: 1, name: eventTitle })).toBeVisible();
    const registered = memberPage.waitForResponse(
      (r) =>
        r.request().method() === "POST" && r.url().endsWith(`/events/${eventId}/registrations`),
    );
    await memberPage.getByRole("button", { name: "Register", exact: true }).click();
    const registration = (await (await registered).json()) as {
      status: string;
      ticket_token?: string;
    };
    expect(registration.status).toBe("confirmed");
    const ticketToken = registration.ticket_token ?? "";
    expect(ticketToken).toMatch(/^[A-Za-z0-9_-]{43}$/);
    const ticket = memberPage.getByTestId("public-event-ticket");
    await expect(ticket).toBeVisible();
    await expect(ticket.locator("svg").first()).toBeVisible();
    await expect(memberPage.locator("body")).not.toContainText(ticketToken);

    // 4. The owner scans the ticket. The first scan checks the member in.
    await page.goto(`/organizations/${org.id}/events/${eventId}/attendance`);
    await expect(page.getByRole("heading", { level: 2, name: "Check in" })).toBeVisible();
    await page.getByLabel("Ticket code").fill(ticketToken);
    await page.getByRole("button", { name: "Check in", exact: true }).click();
    await expect(page.getByTestId("scan-result-success")).toContainText("Checked in");
    await expect(page.getByTestId("scan-result-success")).toContainText("General");

    // 5. A second scan of the same ticket is rejected.
    await page.getByLabel("Ticket code").fill(ticketToken);
    await page.getByRole("button", { name: "Check in", exact: true }).click();
    const duplicate = page.getByTestId("scan-result-ticket_already_used");
    await expect(duplicate).toBeVisible();
    await expect(duplicate).toContainText("Ticket already used");
    await expect(page.getByTestId("scan-result-success")).toHaveCount(0);
    await expect(page.getByTestId("attendance-counts")).toContainText("1");

    await memberContext.close();
  });
});
