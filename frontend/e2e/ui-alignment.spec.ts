import { expect, test, type Page, type Route } from "@playwright/test";

// Spec 05b-ui-alignment, Requirement 6.3: every screen fits a 320 px viewport without horizontal
// scroll. The Supabase Auth boundary and the Joro API are mocked. Screenshots go to test-results/
// (git-ignored) for visual review against the Stitch references.

const USER_ID = "00000000-0000-4000-8000-000000000005";
const ORG_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const PENDING_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const EMAIL = "viewer@example.test";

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

const organization = (id: string, status: string, name: string) => ({
  id,
  slug: `${status}-organization-with-a-long-slug`,
  name,
  description: "We meet every week to plan our community work and keep our records in order.",
  category_code: "community",
  category_label: "Community",
  logo_path: null,
  currency: "PKR",
  status,
  is_owner: true,
  status_reason: null,
  created_at: "2025-01-01T00:00:00Z",
  updated_at: "2025-01-01T00:00:00Z",
});

async function mock(page: Page) {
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
            slug: "approved-organization",
            name: "Riverside Volunteer Network",
            status: "approved",
            is_owner: true,
          },
          {
            id: PENDING_ID,
            slug: "pending-organization",
            name: "Harbor Arts Collective",
            status: "pending",
            is_owner: true,
          },
        ],
      });
    }
    if (path === `/organizations/${ORG_ID}`)
      return json(route, 200, organization(ORG_ID, "approved", "Riverside Volunteer Network"));
    if (path === `/organizations/${PENDING_ID}`)
      return json(route, 200, organization(PENDING_ID, "pending", "Harbor Arts Collective"));
    if (path === "/organization-categories")
      return json(route, 200, [
        { id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", code: "community", label: "Community" },
      ]);
    if (path === "/platform/organizations") {
      const { is_owner: _omit, ...row } = organization(
        PENDING_ID,
        "pending",
        "Harbor Arts Collective",
      );
      void _omit;
      return json(route, 200, [
        { ...row, created_by: USER_ID, decided_by: null, decided_at: null },
      ]);
    }
    return json(route, 404, {
      error: { code: "not_found", message: "Resource not found.", request_id: "e2e" },
    });
  });
}

async function signIn(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/profile$/);
}

async function expectNoHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate<{
    scrollWidth: number;
    clientWidth: number;
  }>(
    "({ scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth })",
  );
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

const SIGNED_IN: readonly (readonly [string, string, string])[] = [
  ["profile", "/profile", "Profile"],
  ["organizations", "/organizations", "Your organizations"],
  ["organization-new", "/organizations/new", "Apply for an organization"],
  ["organization-home", `/organizations/${ORG_ID}`, "Riverside Volunteer Network"],
  ["organization-pending", `/organizations/${PENDING_ID}`, "Harbor Arts Collective"],
  ["platform-review", "/platform/organizations", "Organizations waiting for approval"],
];

const PUBLIC: readonly (readonly [string, string, RegExp | string])[] = [
  ["landing", "/", /Your community operations/],
  ["sign-in", "/sign-in", "Sign in to Joro"],
  ["sign-up", "/sign-up", "Create your Joro account"],
  ["forgot-password", "/forgot-password", "Reset your password"],
  ["reset-password-invalid", "/reset-password", "Reset your password"],
  ["verify-email", "/verify-email", "Confirm your email"],
  ["not-found", "/no-such-page", "Page not found"],
];

for (const [viewport, size] of [
  ["mobile", { width: 320, height: 720 }],
  ["desktop", { width: 1280, height: 900 }],
] as const) {
  test.describe(`${viewport} screens`, () => {
    test.use({ viewport: size });

    test("public screens fit without horizontal scroll", async ({ page }) => {
      await mock(page);
      for (const [name, path, heading] of PUBLIC) {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
        await expectNoHorizontalScroll(page);
        await page.screenshot({
          path: `test-results/ui-alignment/${viewport}-${name}.png`,
          fullPage: true,
        });
      }
    });

    test("signed-in screens fit without horizontal scroll", async ({ page }) => {
      await mock(page);
      await signIn(page);
      for (const [name, path, heading] of SIGNED_IN) {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
        await expectNoHorizontalScroll(page);
        await page.screenshot({
          path: `test-results/ui-alignment/${viewport}-${name}.png`,
          fullPage: true,
        });
      }
      if (viewport === "mobile") {
        // The menu opens in place and still fits.
        await page.getByRole("button", { name: "Menu" }).click();
        await expect(page.getByRole("link", { name: "My organizations" })).toBeVisible();
        await expectNoHorizontalScroll(page);
        await page.screenshot({ path: `test-results/ui-alignment/${viewport}-menu-open.png` });
      } else {
        await expect(page.getByRole("button", { name: "Menu" })).toBeHidden();
        await expect(page.getByRole("link", { name: "Review organizations" })).toBeVisible();
      }
    });
  });
}
