import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({
  access: {
    isPending: false,
    isSuccess: true,
    data: { is_owner: true, permissions: [] as string[] },
  } as Record<string, unknown>,
}));

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/permissions")>();
  return { ...actual, useMyAccess: () => mocks.access };
});

import { TeamRoute } from "./team";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

function show() {
  return renderRoute(<TeamRoute />, {
    path: "/organizations/:organizationId/members",
    url: `/organizations/${ORG}/members`,
  });
}

describe("team page", () => {
  beforeEach(() => {
    mocks.access = {
      isPending: false,
      isSuccess: true,
      data: { is_owner: true, permissions: [] },
    };
  });
  afterEach(() => vi.unstubAllEnvs());

  it("shows loading while access is checked", () => {
    mocks.access = { isPending: true, isSuccess: false, data: undefined };
    show();
    expect(screen.getByText("Loading team...")).toBeTruthy();
  });

  it("shows permission denied without a team permission", () => {
    mocks.access = {
      isPending: false,
      isSuccess: true,
      data: { is_owner: false, permissions: [] },
    };
    show();
    expect(screen.getByTestId("team-permission-denied")).toBeTruthy();
  });

  it("shows the unavailable state when the demo flag is off", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    show();
    expect(await screen.findByTestId("team-unavailable")).toBeTruthy();
  });

  it("offers only Owner, Manager, and Check-in Staff", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show();
    await screen.findByTestId("team-list");
    expect(screen.getByText("Demo data")).toBeTruthy();
    const role = screen.getByLabelText("Role");
    const options = within(role)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(options).toEqual(["Owner", "Manager", "Check-in Staff"]);
  });

  it("adds a pending invitation to the team list", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show();
    await screen.findByTestId("team-list");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.org" } });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "manager" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    const list = screen.getByTestId("team-list");
    const row = (await within(list).findAllByText("new@example.org"))[0]?.closest("li");
    expect(row).toBeTruthy();
    expect(within(row as HTMLElement).getByText("Pending invitation")).toBeTruthy();
    expect(within(row as HTMLElement).getByText("Manager")).toBeTruthy();
  });

  it("rejects an invalid email", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    show();
    await screen.findByTestId("team-list");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    const { container } = show();
    await screen.findByTestId("team-list");
    expect((await axe(container)).violations).toEqual([]);
  });
});
