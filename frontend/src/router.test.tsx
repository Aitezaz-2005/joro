import { render, screen } from "@testing-library/react";
import { RouterProvider } from "react-router";
import { describe, expect, it } from "vitest";

import { createTestRouter } from "@/router";

describe("app routes", () => {
  it("renders the landing hero with the sign-up and sign-in actions at /", () => {
    render(<RouterProvider router={createTestRouter(["/"])} />);
    expect(
      screen.getByRole("heading", { level: 1, name: /Your community operations/ }),
    ).toBeTruthy();
    const getStarted = screen.getAllByRole("link", { name: /Get started/ });
    expect(getStarted.every((link) => link.getAttribute("href") === "/sign-up")).toBe(true);
    const signIn = screen.getAllByRole("link", { name: "Sign in" });
    expect(signIn.every((link) => link.getAttribute("href") === "/sign-in")).toBe(true);
  });

  it("renders the not-found route for an unknown path", () => {
    render(<RouterProvider router={createTestRouter(["/no-such-page"])} />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    const link = screen.getByRole("link", { name: "Back to home" });
    expect(link.getAttribute("href")).toBe("/");
  });
});
