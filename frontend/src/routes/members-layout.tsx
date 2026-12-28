import { Outlet, useLocation, useParams } from "react-router";

import { SectionTabs, type SectionTab } from "@/components/rbac";
import { useMyAccess } from "@/lib/api/permissions";
import { orgPath } from "@/lib/org/paths";

/** Section tabs for the members area. Only entries the caller may use are shown. */
export function MembersLayoutRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const { pathname } = useLocation();
  const access = useMyAccess(organizationId);

  if (!organizationId) return <Outlet />;

  const held = new Set(access.data?.permissions ?? []);
  const isOwner = access.data?.is_owner ?? false;
  const can = (code: string) => isOwner || held.has(code);
  const base = orgPath(organizationId, "members");

  const tabs: SectionTab[] = [{ key: "members", label: "Members", to: base }];
  if (can("members.view")) {
    tabs.push({ key: "applications", label: "Applications", to: `${base}/applications` });
  }
  if (can("team.invite")) {
    tabs.push({ key: "invitations", label: "Invitations", to: `${base}/invitations` });
  }
  if (can("roles.manage")) {
    tabs.push({ key: "roles", label: "Roles", to: `${base}/roles` });
  }

  const segment = pathname.startsWith(`${base}/`)
    ? (pathname.slice(base.length + 1).split("/")[0] ?? "")
    : "";
  const activeKey = tabs.some((tab) => tab.key === segment) ? segment : "members";

  return (
    <div className="grid gap-6">
      <SectionTabs tabs={tabs} activeKey={activeKey} />
      <Outlet />
    </div>
  );
}
