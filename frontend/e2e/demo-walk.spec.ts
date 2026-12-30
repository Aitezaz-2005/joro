import { expect, test } from "@playwright/test";
import {
  EVENT_ID,
  expectNoHorizontalScroll,
  mockBackend,
  SCREENS,
  signIn,
} from "./support/demo-mocks";

// Spec 08-frontend-first, Requirements 6.3, 8.2, 10.4: one walk in demo mode through every
// screen. Demo screens show the "Demo data" badge, and nothing scrolls sideways at 320 px.
test.use({ viewport: { width: 320, height: 720 } });

test("demo walk visits every screen", async ({ page }) => {
  await mockBackend(page);

  // Register as a guest on a real (mocked API) event first, so the ticket page and My tickets
  // have a ticket on this device. The token sits in the URL fragment only (spec 09).
  await page.goto(`/s/chess-circle/events/${EVENT_ID}/register`);
  await page.getByLabel("Name").fill("Ayesha Noor");
  await page.getByLabel("Email").fill("ayesha@example.org");
  await page.getByRole("button", { name: "Get my ticket" }).click();
  await expect(page).toHaveURL(/\/tickets#[A-Za-z0-9_-]{43}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Spring Meetup" })).toBeVisible();
  await expect(page.getByText("Demo data")).toHaveCount(0); // read from the API
  await expectNoHorizontalScroll(page);

  for (const screen of SCREENS.filter((s) => !s.signedIn)) {
    await page.goto(screen.path);
    await expect(page.getByRole("heading", { level: 1, name: screen.heading })).toBeVisible();
    if (screen.demo) await expect(page.getByText("Demo data").first()).toBeVisible();
    else await expect(page.getByText("Demo data")).toHaveCount(0);
    await expectNoHorizontalScroll(page);
  }

  await signIn(page);
  for (const screen of SCREENS.filter((s) => s.signedIn)) {
    await page.goto(screen.path);
    await expect(page.getByRole("heading", { level: 1, name: screen.heading })).toBeVisible();
    if (screen.demo) await expect(page.getByText("Demo data").first()).toBeVisible();
    else await expect(page.getByText("Demo data")).toHaveCount(0);
    await expectNoHorizontalScroll(page);
  }
});
