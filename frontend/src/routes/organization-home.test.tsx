import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({
  organization: {} as Record<string, unknown>,
  refetch: vi.fn(),
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

const DASHBOARD = {
  upcoming_events: 4,
  registrations_this_week: 12,
  check_in_rate: 0.625,
  checked_in_count: 5,
  confirmed_count: 8,
};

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
    mocks.apiFetch.mockReset();
    mocks.apiFetch.mockResolvedValue(DASHBOARD);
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

  it("shows an error with retry when the numbers cannot be loaded", async () => {
    mocks.apiFetch.mockRejectedValueOnce(
      new ApiError({ status: 500, code: "internal_error", message: "x" }),
    );
    mocks.apiFetch.mockResolvedValue(DASHBOARD);
    show();
    expect(await screen.findByTestId("overview-error")).toBeTruthy();
    fireEvent.click(
      within(screen.getByTestId("overview-error")).getByRole("button", { name: "Retry" }),
    );
    expect(await screen.findByTestId("overview-numbers")).toBeTruthy();
  });

  it("shows the three real numbers from one request, without the Demo data badge", async () => {
    mocks.apiFetch.mockResolvedValue(DASHBOARD);
    const { container } = show();
    const numbers = await screen.findByTestId("overview-numbers");
    const items = within(numbers).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(within(items[0] as HTMLElement).getByText("4")).toBeTruthy();
    expect(within(items[1] as HTMLElement).getByText("12")).toBeTruthy();
    expect(within(items[2] as HTMLElement).getByText("63%")).toBeTruthy();
    expect(screen.getByText("5 of 8 checked in")).toBeTruthy();
    expect(screen.queryByText("Demo data")).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    expect(mocks.apiFetch.mock.calls[0]?.[0]).toBe(`/organizations/${ORG}/dashboard`);
    expect(container.textContent).not.toMatch(/cashbook|finance|announcement|payment/i);
    expect((await axe(container)).violations).toEqual([]);
  });
});
