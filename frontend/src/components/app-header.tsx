import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { OrganizationSwitcher } from "@/components/organization-switcher";
import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api/me";
import { useMyOrganizations } from "@/lib/api/organizations";
import { signOut } from "@/lib/auth/auth-client";

/** Top bar showing the signed-in user's display name and a sign-out action. */
export function AppHeader() {
  const me = useMe();
  const isPlatformAdmin = useMyOrganizations().data?.is_platform_admin === true;
  const navigate = useNavigate();
  const [pending, setPending] = useState(false);

  async function handleSignOut() {
    setPending(true);
    try {
      await signOut();
    } finally {
      setPending(false);
      void navigate("/sign-in", { replace: true });
    }
  }

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 px-4 py-3">
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <span className="text-sm font-semibold">Joro</span>
        <nav aria-label="Organizations" className="flex min-w-0 flex-wrap items-center gap-2">
          <OrganizationSwitcher />
          <Button asChild variant="ghost" size="sm">
            <Link to="/organizations">My organizations</Link>
          </Button>
          {isPlatformAdmin ? (
            <Button asChild variant="ghost" size="sm">
              <Link to="/platform/organizations">Review organizations</Link>
            </Button>
          ) : null}
        </nav>
      </div>
      <div className="flex min-w-0 items-center gap-3">
        <span className="truncate text-sm" data-testid="header-display-name">
          {me.data?.display_name ?? ""}
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={pending}
          onClick={handleSignOut}
        >
          Sign out
        </Button>
      </div>
    </header>
  );
}
