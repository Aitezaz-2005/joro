import { render, screen } from "@testing-library/react";
import { RouterProvider } from "react-router";
import { describe, expect, it } from "vitest";

import { createTestRouter } from "@/router";

describe("app routes", () => {
  it("renders the Joro heading and placeholder sentence at /", () => {
    render(<RouterProvider router={createTestRouter(["/"])} />);
    expect(screen.getByRole("heading", { name: "Joro" })).toBeTruthy();
    expect(screen.getByText(/Features arrive in later stages/)).toBeTruthy();
  });

  it("renders the not-found route for an unknown path", () => {
    render(<RouterProvider router={createTestRouter(["/no-such-page"])} />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    const link = screen.getByRole("link", { name: "Back to home" });
    expect(link.getAttribute("href")).toBe("/");
  });
});
