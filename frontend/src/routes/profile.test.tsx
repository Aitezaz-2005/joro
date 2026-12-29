import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import { renderRoute } from "@/test/render-route";

const mocks = vi.hoisted(() => ({
  me: {} as Record<string, unknown>,
  signOut: vi.fn(),
  refetch: vi.fn(),
}));

vi.mock("@/components/app-shell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/components/email-verification-notice", () => ({ EmailVerificationNotice: () => null }));
vi.mock("@/lib/auth/session-store", () => ({ useSession: () => ({ signOut: mocks.signOut }) }));
vi.mock("@/lib/api/me", () => ({
  useMe: () => mocks.me,
  useUpdateDisplayName: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRequestDeactivation: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

import { ProfileRoute } from "./profile";

const ME = {
  id: "u1",
  email: "sam@example.org",
  email_verified: true,
  display_name: "Sam Organizer",
  deactivation_requested: false,
  created_at: "2030-01-01T00:00:00Z",
};

function show() {
  return renderRoute(<ProfileRoute />, { path: "/profile", url: "/profile" });
}

describe("simple profile", () => {
  beforeEach(() => {
    mocks.signOut.mockReset().mockResolvedValue(undefined);
    mocks.me = { isPending: false, isError: false, data: ME };
  });

  it("shows loading", () => {
    mocks.me = { isPending: true, isError: false };
    show();
    expect(screen.getByText("Loading your profile...")).toBeTruthy();
  });

  it("shows an error with retry", () => {
    mocks.me = { isPending: false, isError: true, refetch: mocks.refetch };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(mocks.refetch).toHaveBeenCalled();
  });

  it("shows name, email, and sign-out in one card", async () => {
    const { container } = show();
    expect(screen.getByTestId("profile-display-name").textContent).toBe("Sam Organizer");
    expect(screen.getByText("sam@example.org")).toBeTruthy();
    expect(container.querySelectorAll('[data-slot="card"]').length).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Sign out of this device" }));
    expect(mocks.signOut).toHaveBeenCalledWith("/profile");
    expect((await axe(container)).violations).toEqual([]);
  });
});
