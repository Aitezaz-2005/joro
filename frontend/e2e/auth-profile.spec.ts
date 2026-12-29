import { expect, test, type Page, type Route } from "@playwright/test";

// Critical flow for 03-authentication-profiles. The Supabase Auth boundary and the
// /api/v1/me backend are mocked with page.route, so no real credentials or services are used.
// Route patterns match any host, so they work whatever VITE_* values the app was built with.

const EMAIL = "member@example.test";
const PASSWORD = "correct horse battery";
const USER_ID = "00000000-0000-4000-8000-000000000001";

const CORS_HEADERS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "*",
  "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
  "access-control-expose-headers": "Retry-After",
};

function base64Url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}

/** Unsigned placeholder token. It is only shaped like a JWT and is never verified. */
function fakeAccessToken(): string {
  const now = Math.floor(Date.now() / 1000);
  const header = base64Url({ alg: "HS256", typ: "JWT" });
  const payload = base64Url({
    sub: USER_ID,
    role: "authenticated",
    aud: "authenticated",
    email: EMAIL,
    iat: now,
    exp: now + 3600,
  });
  return `${header}.${payload}.development-simulation`;
}

const authUser = {
  id: USER_ID,
  aud: "authenticated",
  role: "authenticated",
  email: EMAIL,
  email_confirmed_at: "2025-01-01T00:00:00Z",
  app_metadata: {},
  user_metadata: {},
  created_at: "2025-01-01T00:00:00Z",
};

function json(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    headers: CORS_HEADERS,
    body: JSON.stringify(body),
  });
}

interface Calls {
  signUp: number;
  signIn: number;
  logout: number;
  patchBodies: unknown[];
  meAuthHeaders: (string | undefined)[];
}

/** Installs the mocks and returns counters so the test can assert the boundary was used. */
async function mockBackends(page: Page): Promise<Calls> {
  const calls: Calls = { signUp: 0, signIn: 0, logout: 0, patchBodies: [], meAuthHeaders: [] };
  let displayName = "member";

  await page.route("**/auth/v1/**", async (route) => {
    const request = route.request();
    if (request.method() === "OPTIONS") {
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    }
    const url = new URL(request.url());
    if (url.pathname.endsWith("/auth/v1/signup")) {
      calls.signUp += 1;
      // Email confirmation is enabled, so sign-up returns a user and no session.
      return json(route, 200, { ...authUser, email_confirmed_at: null });
    }
    if (url.pathname.endsWith("/auth/v1/token")) {
      calls.signIn += 1;
      return json(route, 200, {
        access_token: fakeAccessToken(),
        refresh_token: "development-simulation-refresh",
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: authUser,
      });
    }
    if (url.pathname.endsWith("/auth/v1/logout")) {
      calls.logout += 1;
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    }
    return json(route, 404, { code: "not_found", message: "not mocked" });
  });

  await page.route("**/api/v1/me", async (route) => {
    const request = route.request();
    if (request.method() === "OPTIONS") {
      return route.fulfill({ status: 204, headers: CORS_HEADERS });
    }
    calls.meAuthHeaders.push(request.headers()["authorization"]);
    if (request.method() === "PATCH") {
      const body = request.postDataJSON() as { display_name: string };
      calls.patchBodies.push(body);
      displayName = body.display_name;
    }
    return json(route, 200, {
      id: USER_ID,
      email: EMAIL,
      email_verified: true,
      display_name: displayName,
      deactivation_requested: false,
      created_at: "2025-01-01T00:00:00Z",
    });
  });

  return calls;
}

test("sign up, verification notice, sign in, edit display name, sign out", async ({ page }) => {
  const calls = await mockBackends(page);

  // Sign up.
  await page.goto("/sign-up");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();

  // Verification notice.
  await expect(page.getByRole("heading", { level: 1, name: "Check your email" })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("confirm it");
  expect(calls.signUp).toBe(1);

  // Sign in.
  await page.getByRole("link", { name: "Back to sign in" }).click();
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByTestId("profile-display-name")).toHaveText("member");
  expect(calls.signIn).toBe(1);
  expect(calls.meAuthHeaders[0]).toMatch(/^Bearer \S+/);

  // Edit the display name.
  await page.getByLabel("Display name", { exact: true }).fill("Ayesha Khan");
  await page.getByRole("button", { name: "Save display name" }).click();
  await expect(page.getByText("Display name saved.")).toBeVisible();
  await expect(page.getByTestId("profile-display-name")).toHaveText("Ayesha Khan");
  await expect(page.getByTestId("header-display-name")).toHaveText("Ayesha Khan");
  expect(calls.patchBodies).toEqual([{ display_name: "Ayesha Khan" }]);

  // Sign out.
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading", { level: 1, name: "Sign in to Joro" })).toBeVisible();
  expect(calls.logout).toBe(1);

  // The protected route is no longer reachable.
  await page.goto("/profile");
  await expect(page).toHaveURL(/\/sign-in/);
});

test.describe("320 px viewport", () => {
  test.use({ viewport: { width: 320, height: 640 } });

  for (const [path, heading] of [
    ["/sign-in", "Sign in to Joro"],
    ["/sign-up", "Create your Joro account"],
    ["/forgot-password", "Reset your password"],
  ] as const) {
    test(`${path} has no horizontal scroll`, async ({ page }) => {
      await mockBackends(page);
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();

      // A string expression keeps this file free of DOM typings (e2e is type-checked without the dom lib).
      const { scrollWidth, clientWidth } = await page.evaluate<{
        scrollWidth: number;
        clientWidth: number;
      }>(
        "({ scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth })",
      );
      expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
    });
  }
});
