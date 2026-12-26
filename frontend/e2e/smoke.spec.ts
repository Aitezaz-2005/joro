import { expect, test } from "@playwright/test";

test("home route shows the Joro heading and placeholder sentence", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Joro" })).toBeVisible();
  await expect(page.getByText("Features arrive in later stages.")).toBeVisible();
});
