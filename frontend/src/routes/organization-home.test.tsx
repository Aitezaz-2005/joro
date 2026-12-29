import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({
  organization: {} as Record<string, unknown>,
  refetch: vi.fn(),
}));

vi.mock("@/lib/api/organizations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/organizations")>();
  return {
    ...actual,
    useOrganization: () => mocks.organization,
    useUpdateOrganization: () => ({ mutateAsync: vi.fn(), isPending: false }),
  };
});

import { OrganizationHomeRoute } from "./organization-home";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

const ORGANIZATION = {
  id: ORG,
  name: "Chess Circle",
  slug: "chess",
  description: "",
  category_label: "Community",
  currency: "PKR",
  status: "approved",
  is_owner: false,
  updated_at: "2030-01-01T00:00:00Z",
};

function show() {
  return renderRoute(<OrganizationHomeRoute />, {
    path: "/organizations/:organizationId",
    url: `/organizations/${ORG}`,
  });
}

describe("organizer dashboard", () => {
  beforeEach(() => {
    mocks.refetch.mockReset();
    mocks.organization = { isPending: false, isError: false, data: ORGANIZATION };
  });
  afterEach(() => vi.unstubAllEnvs());

  it("shows loading", () => {
    mocks.organization = { isPending: true, isError: false };
    show();
    expect(screen.getByText("Loading...")).toBeTruthy();
  });

  it("shows an error with retry", () => {
    mocks.organization = { isPending: false, isError: true, refetch: mocks.refetch };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(mocks.refetch).toHaveBeenCalled();
  });

  it("shows the numbers-unavailable state when the demo flag is off", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "false");
    show();
    expect(await screen.findByTestId("overview-unavailable")).toBeTruthy();
  });

  it("shows at most four numbers and no finance or announcement tiles", async () => {
    vi.stubEnv("VITE_USE_DEMO_DATA", "true");
    const { container } = show();
    const numbers = await screen.findByTestId("overview-numbers");
    expect(within(numbers).getAllByRole("listitem").length).toBeLessThanOrEqual(4);
    expect(screen.getByText("Demo data")).toBeTruthy();
    expect(container.textContent).not.toMatch(/cashbook|finance|announcement|payment/i);
    expect((await axe(container)).violations).toEqual([]);
  });
});
