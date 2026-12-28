import { expect, test } from "@playwright/test";

test("home route shows the landing hero and its actions", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { level: 1, name: /Your community operations/ }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Get started" }).first()).toHaveAttribute(
    "href",
    "/sign-up",
  );
});
