import {
  Building2,
  CalendarDays,
  Ticket,
  ClipboardCheck,
  LayoutGrid,
  LogOut,
  Menu,
  UserRound,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { NavLink, useLocation, useMatch } from "react-router";

import { BrandMark } from "@/components/brand";
import { OrganizationSwitcher } from "@/components/organization-switcher";
import { SiteFooter } from "@/components/site-footer";
import { Button } from "@/components/ui/button";
import { useMe } from "@/lib/api/me";
import { useMyOrganizations } from "@/lib/api/organizations";
import { useRefetchAccessOnForbidden } from "@/lib/api/permissions";
import { useSession } from "@/lib/auth/session-store";
import { readStored, resolveCurrentOrganization } from "@/lib/org/current-organization";
import { eventsPath, MY_TICKETS_PATH, orgPath } from "@/lib/org/paths";
import { cn } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Match the path exactly (NavLink `end`). */
  end?: boolean;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const letters = parts.length > 1 ? [parts[0], parts[parts.length - 1]] : parts;
  return (
    letters
      .map((part) => Array.from(part ?? "")[0] ?? "")
      .join("")
      .toUpperCase() || "?"
  );
}

/** The organization the "Overview" link opens: the one in the URL, else the stored or first one. */
function useCurrentOrganizationId(): string | null {
  const { session } = useSession();
  const items = useMyOrganizations().data?.items ?? [];
  const match = useMatch("/organizations/:organizationId/*");
  const routeId = match?.params.organizationId ?? null;
  if (routeId !== null && items.some((item) => item.id === routeId)) return routeId;
  const userId = session?.user.id ?? null;
  return resolveCurrentOrganization(userId ? readStored(userId) : null, items);
}

/**
 * Signed-in frame (spec 05b, Requirement 4.3 to 4.6). One DOM tree for every viewport: below
 * 768 px the aside is a top bar whose navigation collapses behind "Menu"; from 768 px it is a
 * sidebar. Each link exists once, and only routes that exist are linked.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const me = useMe();
  const isPlatformAdmin = useMyOrganizations().data?.is_platform_admin === true;
  const myOrganizations = useMyOrganizations().data?.items ?? [];
  const currentId = useCurrentOrganizationId();
  useRefetchAccessOnForbidden(currentId ?? undefined);
  const currentApproved = myOrganizations.some(
    (item) => item.id === currentId && item.status === "approved",
  );
  const { signOut } = useSession();
  const location = useLocation();
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);

  const items: NavItem[] = [
    ...(currentId
      ? [{ to: orgPath(currentId), label: "Overview", icon: LayoutGrid, end: true }]
      : []),
    ...(currentId && currentApproved
      ? [{ to: orgPath(currentId, "members"), label: "Team", icon: Users }]
      : []),
    ...(currentId && currentApproved
      ? [{ to: eventsPath(currentId), label: "Events", icon: CalendarDays }]
      : []),
    { to: MY_TICKETS_PATH, label: "My tickets", icon: Ticket },
    { to: "/organizations", label: "My organizations", icon: Building2, end: true },
    ...(isPlatformAdmin
      ? [{ to: "/platform/organizations", label: "Review organizations", icon: ClipboardCheck }]
      : []),
    { to: "/profile", label: "Profile", icon: UserRound },
  ];

  async function handleSignOut() {
    setPending(true);
    try {
      // The route guard then shows a plain /sign-in for this page (Requirement 7.1).
      await signOut(location.pathname + location.search + location.hash);
    } finally {
      setPending(false);
    }
  }

  const displayName = me.data?.display_name ?? "";

  return (
    <div className="min-h-svh bg-background md:grid md:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className="border-b border-outline-variant bg-surface md:sticky md:top-0 md:flex md:h-svh md:flex-col md:border-r md:border-b-0">
        <div className="flex items-center justify-between gap-3 px-4 py-3 md:py-4">
          <BrandMark />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-10 md:hidden"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
            Menu
          </Button>
        </div>

        <div className="px-4 pb-3 md:pb-4">
          <OrganizationSwitcher className="w-full max-w-none" />
        </div>

        <div
          id={panelId}
          className={cn(
            "flex-col gap-4 border-t border-outline-variant px-4 py-4 md:flex md:flex-1 md:border-t-0 md:pt-0",
            open ? "flex" : "hidden",
          )}
        >
          <nav aria-label="Primary">
            <ul className="grid gap-1">
              {items.map((item) => (
                <li key={item.label}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    onClick={() => setOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "flex min-h-10 items-center gap-3 rounded-md px-3 text-label-lg text-on-surface-variant outline-none",
                        "transition-colors duration-state-change hover:bg-surface-container hover:text-on-surface",
                        "focus-visible:ring-[3px] focus-visible:ring-ring/40",
                        isActive &&
                          "bg-primary-container text-on-primary-container hover:bg-primary-container hover:text-on-primary-container",
                      )
                    }
                  >
                    <item.icon aria-hidden="true" className="size-5 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>

          <div className="grid gap-3 border-t border-outline-variant pt-4 md:mt-auto">
            <div className="flex min-w-0 items-center gap-3">
              <span
                aria-hidden="true"
                className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-primary-container text-label-lg text-on-primary-container"
              >
                {displayName ? initials(displayName) : ""}
              </span>
              <span
                className="min-w-0 flex-1 truncate text-label-lg text-on-surface"
                data-testid="header-display-name"
              >
                {displayName}
              </span>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-10 w-full"
              disabled={pending}
              onClick={handleSignOut}
            >
              <LogOut aria-hidden="true" />
              Sign out
            </Button>
          </div>
        </div>
      </aside>

      <div className="flex min-h-svh min-w-0 flex-col">
        <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
          {children}
        </main>
        <SiteFooter />
      </div>
    </div>
  );
}
