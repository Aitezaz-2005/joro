import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { ApiError } from "@/lib/api/errors";
import type { Membership } from "@/lib/api/members";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({
  access: {
    isPending: false,
    isSuccess: true,
    data: { membership_id: "m-owner", is_owner: true, permissions: [] as string[] },
  } as Record<string, unknown>,
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/api/permissions", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/permissions")>();
  return { ...actual, useMyAccess: () => mocks.access };
});

vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, apiFetch: mocks.apiFetch };
});

import { TeamRoute } from "./team";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const MANAGER_ROLE = "role-admin";
const STAFF_ROLE = "role-staff";

function role(id: string, template: string, name: string) {
  return {
    id,
    name,
    description: "",
    template_key: template,
    is_locked: false,
    permission_codes: [],
    member_count: 0,
    created_at: "2030-01-01T00:00:00Z",
    updated_at: "2030-01-01T00:00:00Z",
  };
}

function member(id: string, name: string, overrides: Partial<Membership> = {}): Membership {
  return {
    id,
    user_id: `u-${id}`,
    display_name: name,
    email: `${name.split(" ")[0]?.toLowerCase()}@example.org`,
    status: "active",
    is_owner: false,
    roles: [],
    requested_at: null,
    joined_at: null,
    status_changed_at: null,
    ...overrides,
  };
}

const MEMBERS = [
  member("m-owner", "Amina Khan", { is_owner: true }),
  member("m-manager", "Bilal Ahmed", { roles: [{ id: MANAGER_ROLE, name: "Administrator" }] }),
  member("m-staff", "Sara Malik", { roles: [{ id: STAFF_ROLE, name: "Check-in Staff" }] }),
];

type Handler = (path: string, options?: { method?: string; body?: unknown }) => unknown;

function serve(overrides: Record<string, Handler> = {}) {
  mocks.apiFetch.mockImplementation(
    (path: string, options?: { method?: string; body?: unknown }) => {
      for (const [prefix, handler] of Object.entries(overrides)) {
        if (path.includes(prefix)) return Promise.resolve().then(() => handler(path, options));
      }
      if (path.includes("/memberships?")) {
        return Promise.resolve({ items: MEMBERS, total: 3, limit: 25, offset: 0 });
      }
      if (path.endsWith("/roles")) {
        return Promise.resolve([
          role("role-owner", "owner", "Owner"),
          role(MANAGER_ROLE, "administrator", "Administrator"),
          role(STAFF_ROLE, "check_in_staff", "Check-in Staff"),
          role("role-member", "member", "Member"),
        ]);
      }
      if (path.includes("/invitations?")) {
        return Promise.resolve({ items: [], total: 0, limit: 10, offset: 0 });
      }
      return Promise.reject(new Error(`unexpected ${path}`));
    },
  );
}

function show() {
  return renderRoute(<TeamRoute />, {
    path: "/organizations/:organizationId/members",
    url: `/organizations/${ORG}/members`,
  });
}

function row(name: string): HTMLElement {
  return screen.getByText(name).closest("li") as HTMLElement;
}

describe("team page", () => {
  beforeEach(() => {
    mocks.apiFetch.mockReset();
    mocks.access = {
      isPending: false,
      isSuccess: true,
      data: { membership_id: "m-owner", is_owner: true, permissions: [] },
    };
  });

  it("shows loading while access is checked", () => {
    mocks.access = { isPending: true, isSuccess: false, data: undefined };
    serve();
    show();
    expect(screen.getByText("Loading team...")).toBeTruthy();
  });

  it("shows permission denied without a team permission (Check-in Staff)", () => {
    mocks.access = {
      isPending: false,
      isSuccess: true,
      data: { membership_id: "m-staff", is_owner: false, permissions: ["attendance.scan"] },
    };
    serve();
    show();
    expect(screen.getByTestId("team-permission-denied")).toBeTruthy();
    expect(mocks.apiFetch).not.toHaveBeenCalled();
  });

  it("lists real members with the three UI roles and no Demo data badge", async () => {
    serve();
    show();
    await screen.findByTestId("team-list");
    expect(screen.queryByText("Demo data")).toBeNull();
    expect(within(row("Amina Khan")).getByText("Owner")).toBeTruthy();
    const managerSelect = within(row("Bilal Ahmed")).getByLabelText("Role of Bilal Ahmed");
    expect((managerSelect as HTMLSelectElement).value).toBe("manager");
    const staffSelect = within(row("Sara Malik")).getByLabelText("Role of Sara Malik");
    expect((staffSelect as HTMLSelectElement).value).toBe("check_in_staff");
    // The Owner row has no role select and no Remove button.
    expect(within(row("Amina Khan")).queryByRole("combobox")).toBeNull();
    expect(within(row("Amina Khan")).queryByRole("button", { name: "Remove" })).toBeNull();
  });

  it("invites with the mapped role ID and shows the link once, labelled as simulated", async () => {
    serve({
      "/invitations": (_path, options) => {
        if (options?.method !== "POST") return { items: [], total: 0, limit: 10, offset: 0 };
        return {
          id: "inv-1",
          email: "new@example.org",
          status: "pending",
          role_ids: [STAFF_ROLE],
          expires_at: "2030-01-08T00:00:00Z",
          created_at: "2030-01-01T00:00:00Z",
          invited_by_display_name: "Amina Khan",
          token: "T".repeat(43),
          accept_path: `/invitations/accept#token=${"T".repeat(43)}`,
          delivery: "development_simulation",
        };
      },
    });
    show();
    await screen.findByTestId("team-list");
    const roleSelect = screen.getByLabelText("Role");
    const options = within(roleSelect)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(options).toEqual(["Manager", "Check-in Staff"]);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.org" } });
    fireEvent.click(screen.getByRole("button", { name: "Create invitation link" }));
    const link = (await screen.findByLabelText("Invitation link")) as HTMLInputElement;
    expect(link.value).toContain("/invitations/accept#token=");
    expect(screen.getByText(/Development simulation/)).toBeTruthy();
    const post = mocks.apiFetch.mock.calls.find(([, o]) => o?.method === "POST");
    expect(post?.[1]?.body).toEqual({ email: "new@example.org", role_ids: [STAFF_ROLE] });
  });

  it("changes a role by replacing the role set with the mapped role ID", async () => {
    serve({ "/m-staff/roles": () => member("m-staff", "Sara Malik") });
    show();
    await screen.findByTestId("team-list");
    fireEvent.change(screen.getByLabelText("Role of Sara Malik"), {
      target: { value: "manager" },
    });
    await waitFor(() =>
      expect(mocks.apiFetch).toHaveBeenCalledWith(
        `/organizations/${ORG}/memberships/m-staff/roles`,
        expect.objectContaining({ method: "PUT", body: { role_ids: [MANAGER_ROLE] } }),
      ),
    );
  });

  it("removes a member after confirmation", async () => {
    serve({ "/m-staff/decision": () => member("m-staff", "Sara Malik", { status: "removed" }) });
    show();
    await screen.findByTestId("team-list");
    fireEvent.click(within(row("Sara Malik")).getByRole("button", { name: "Remove" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() =>
      expect(mocks.apiFetch).toHaveBeenCalledWith(
        `/organizations/${ORG}/memberships/m-staff/decision`,
        expect.objectContaining({ method: "POST", body: { decision: "remove" } }),
      ),
    );
  });

  it("shows the last-owner rule when the server refuses a change", async () => {
    serve({
      "/m-manager/roles": () => {
        throw new ApiError({ status: 409, code: "owner_protected", message: "x" });
      },
    });
    show();
    await screen.findByTestId("team-list");
    fireEvent.change(screen.getByLabelText("Role of Bilal Ahmed"), {
      target: { value: "check_in_staff" },
    });
    expect((await within(row("Bilal Ahmed")).findByRole("alert")).textContent).toContain(
      "always keeps its Owner",
    );
  });

  it("does not let a Manager change their own role", async () => {
    mocks.access = {
      isPending: false,
      isSuccess: true,
      data: {
        membership_id: "m-manager",
        is_owner: false,
        permissions: ["members.view", "members.manage", "roles.manage", "team.invite"],
      },
    };
    serve();
    show();
    await screen.findByTestId("team-list");
    expect(within(row("Bilal Ahmed")).queryByRole("combobox")).toBeNull();
    expect(within(row("Sara Malik")).getByLabelText("Role of Sara Malik")).toBeTruthy();
  });

  it("rejects an invalid email", async () => {
    serve();
    show();
    await screen.findByTestId("team-list");
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Create invitation link" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeTruthy();
  });

  it("has no axe violations", async () => {
    serve();
    const { container } = show();
    await screen.findByTestId("team-list");
    expect((await axe(container)).violations).toEqual([]);
  });
});
