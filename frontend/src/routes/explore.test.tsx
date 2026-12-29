import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ fail: false }));

vi.mock("@/demo", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/demo")>();
  return {
    ...actual,
    listExploreEvents: () => {
      if (mocks.fail) throw new Error("boom");
      return actual.listExploreEvents();
    },
  };
});

import { ExploreRoute } from "./explore";

function show() {
  return renderRoute(<ExploreRoute />, { path: "/explore", url: "/explore" });
}

describe("explore events", () => {
  beforeEach(() => {
    mocks.fail = false;
  });
  afterEach(() => vi.unstubAllEnvs());

  it("shows loading, then the unavailable state when the demo flag is off", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    show();
    expect(screen.getByText("Loading events...")).toBeTruthy();
    expect(await screen.findByTestId("explore-unavailable")).toBeTruthy();
    expect(screen.queryByText("Demo data")).toBeNull();
  });

  it("shows an error state with retry", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    mocks.fail = true;
    show();
    expect(await screen.findByTestId("explore-error")).toBeTruthy();
    mocks.fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("list", { name: "Events" })).toBeTruthy();
  });

  it("lists demo events with the Demo data badge and filters by text, city and category", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show();
    const list = await screen.findByRole("list", { name: "Events" });
    expect(screen.getByText("Demo data")).toBeTruthy();
    const total = within(list).getAllByRole("listitem").length;
    expect(total).toBeGreaterThan(3);

    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "ROBOT" } });
    await waitFor(() =>
      expect(
        within(screen.getByRole("list", { name: "Events" })).getAllByRole("listitem"),
      ).toHaveLength(2),
    );
    expect(screen.getByText("Robot Build Night")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("City"), { target: { value: "Karachi" } });
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "Community" } });
    await waitFor(() =>
      expect(
        within(screen.getByRole("list", { name: "Events" })).getAllByRole("listitem"),
      ).toHaveLength(1),
    );
    expect(screen.getByText("Tree Planting Drive")).toBeTruthy();
  });

  it("shows an empty state with a control that clears the filters", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show();
    await screen.findByRole("list", { name: "Events" });
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "zzzz-no-match" } });
    expect(await screen.findByTestId("explore-no-match")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByRole("list", { name: "Events" })).toBeTruthy();
    expect((screen.getByLabelText("Search") as HTMLInputElement).value).toBe("");
  });

  it("has no axe violations", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    const { container } = show();
    await screen.findByRole("list", { name: "Events" });
    expect((await axe(container)).violations).toEqual([]);
  });
});
