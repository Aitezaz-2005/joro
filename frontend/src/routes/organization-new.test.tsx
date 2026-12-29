import { fireEvent, screen } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({ create: vi.fn() }));

vi.mock("@/components/app-shell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/lib/api/me", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/me")>();
  return {
    ...actual,
    useMe: () => ({
      isPending: false,
      isError: false,
      data: { display_name: "Sam Organizer", email: "sam@example.org" },
    }),
  };
});
vi.mock("@/lib/api/organizations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/organizations")>();
  return {
    ...actual,
    useCategories: () => ({
      isPending: false,
      isError: false,
      data: [{ id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", code: "community", label: "Community" }],
    }),
    useCreateOrganization: () => ({ mutateAsync: mocks.create, isPending: false }),
  };
});

import { OrganizationNewRoute } from "./organization-new";

beforeAll(() => {
  const proto = Element.prototype as unknown as Record<string, unknown>;
  proto.hasPointerCapture ??= () => false;
  proto.scrollIntoView ??= () => undefined;
});

function show() {
  return renderRoute(<OrganizationNewRoute />, {
    path: "/organizations/new",
    url: "/organizations/new",
  });
}

describe("guided organization signup", () => {
  beforeEach(() => mocks.create.mockReset());

  it("shows a progress indicator and moves through the steps", async () => {
    show();
    expect(screen.getByTestId("step-count").textContent).toBe("Step 1 of 3");
    expect(screen.getByText("Sam Organizer")).toBeTruthy();
    const current = screen
      .getByRole("list", { name: "Progress" })
      .querySelector("[aria-current=step]");
    expect(current?.textContent).toBe("Account");

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByTestId("step-count").textContent).toBe("Step 2 of 3");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByTestId("step-count").textContent).toBe("Step 1 of 3");
  });

  it("validates the details before the review step", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Review application" }));
    expect(await screen.findByText("Use 3 to 100 characters.")).toBeTruthy();
    expect(screen.getByTestId("step-count").textContent).toBe("Step 2 of 3");
    expect(mocks.create).not.toHaveBeenCalled();
  });

  it("has no axe violations", async () => {
    const { container } = show();
    expect((await axe(container)).violations).toEqual([]);
  });
});
