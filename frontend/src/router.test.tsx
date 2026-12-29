import { render, screen } from "@testing-library/react";
import { RouterProvider, type RouteObject } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { createTestRouter, routes } from "@/router";

function leaves(list: RouteObject[]): RouteObject[] {
  return list.flatMap((route) => [
    ...(route.path !== undefined || route.index ? [route] : []),
    ...leaves(route.children ?? []),
  ]);
}

vi.mock("@/routes/public-event", () => ({ PublicEventRoute: () => <p>Event page</p> }));

describe("app routes", () => {
  it("renders the landing hero with the sign-up and sign-in actions at /", async () => {
    render(<RouterProvider router={createTestRouter(["/"])} />);
    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: /Your community operations/ },
        { timeout: 5000 },
      ),
    ).toBeTruthy();
    const getStarted = screen.getAllByRole("link", { name: /Get started/ });
    expect(getStarted.every((link) => link.getAttribute("href") === "/sign-up")).toBe(true);
    const signIn = screen.getAllByRole("link", { name: "Sign in" });
    expect(signIn.every((link) => link.getAttribute("href") === "/sign-in")).toBe(true);
    const explore = screen.getAllByRole("link", { name: "Explore events" });
    expect(explore.every((link) => link.getAttribute("href") === "/explore")).toBe(true);
  });

  it("renders the not-found route for an unknown path", async () => {
    render(<RouterProvider router={createTestRouter(["/no-such-page"])} />);
    expect(
      await screen.findByRole("heading", { name: "Page not found" }, { timeout: 5000 }),
    ).toBeTruthy();
    const link = screen.getByRole("link", { name: "Back to home" });
    expect(link.getAttribute("href")).toBe("/");
  });

  it("loads every route module lazily, so each one is its own chunk", () => {
    const eager = leaves(routes).filter(
      (route) =>
        route.lazy === undefined &&
        route.element !== undefined &&
        route.path !== "/public/:slug/events/:eventId",
    );
    expect(eager).toEqual([]);
    expect(leaves(routes).filter((route) => route.lazy !== undefined).length).toBeGreaterThan(20);
  });

  it("registers every version 1 path", () => {
    const paths = leaves(routes).map((route) => route.path);
    for (const path of [
      "/explore",
      "/s/:slug",
      "/s/:slug/events/:eventId",
      "/s/:slug/events/:eventId/register",
      "/tickets/:token",
      "/my-tickets",
      "/profile",
      "/organizations/new",
      "events",
      "events/new",
      "events/:eventId/edit",
      "events/:eventId/registrations",
      "events/:eventId/attendance",
      "members",
      "/platform/organizations",
    ]) {
      expect(paths, path).toContain(path);
    }
  });

  it("registers no route for paused features", () => {
    const paths = leaves(routes).map((route) => route.path);
    expect(paths).not.toContain("members/roles");
    expect(paths).not.toContain("members/applications");
    expect(paths).not.toContain("members/invitations");
    expect(paths).not.toContain("/organizations/join");
  });

  it("redirects the old public event path to the new event page path", async () => {
    const router = createTestRouter(["/public/chess/events/e1"]);
    render(<RouterProvider router={router} />);
    await screen.findByText("Event page", {}, { timeout: 5000 });
    expect(router.state.location.pathname).toBe("/s/chess/events/e1");
  });
});
