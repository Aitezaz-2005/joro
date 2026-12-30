import { expect, test } from "@playwright/test";
import { EVENT_ID, mockBackend, SCREENS, signIn } from "./support/demo-mocks";

// Spec 08-frontend-first, Requirement 10.1: a screenshot of every screen at 1440 px and 390 px
// for comparison with each design screen.png. Output: test-results/design-check/ (git-ignored).
for (const [label, size] of [
  ["1440", { width: 1440, height: 1000 }],
  ["390", { width: 390, height: 844 }],
] as const) {
  test(`design screenshots at ${label} px`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.setViewportSize(size);
    await mockBackend(page);
    await page.goto(`/s/chess-circle/events/${EVENT_ID}/register`);
    await page.getByLabel("Name").fill("Ayesha Noor");
    await page.getByLabel("Email").fill("ayesha@example.org");
    await page.getByRole("button", { name: "Get my ticket" }).click();
    await expect(page).toHaveURL(/\/tickets#/);
    await expect(page.getByRole("heading", { level: 1, name: "Spring Meetup" })).toBeVisible();
    await page.screenshot({
      path: `test-results/design-check/${label}-ticket.png`,
      fullPage: true,
    });

    for (const screen of SCREENS.filter((s) => !s.signedIn)) {
      await page.goto(screen.path);
      await expect(page.getByRole("heading", { level: 1, name: screen.heading })).toBeVisible();
      await page.screenshot({
        path: `test-results/design-check/${label}-${screen.name}.png`,
        fullPage: true,
      });
    }
    await signIn(page);
    for (const screen of SCREENS.filter((s) => s.signedIn)) {
      await page.goto(screen.path);
      await expect(page.getByRole("heading", { level: 1, name: screen.heading })).toBeVisible();
      await page.screenshot({
        path: `test-results/design-check/${label}-${screen.name}.png`,
        fullPage: true,
      });
    }
  });
}
