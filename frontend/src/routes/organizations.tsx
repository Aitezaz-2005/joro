import { Building2, ChevronRight, Plus } from "lucide-react";
import { Link } from "react-router";

import { AppShell } from "@/components/app-shell";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { OrganizationStatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useMyOrganizations } from "@/lib/api/organizations";
import { orgPath } from "@/lib/org/paths";

function ApplyButton() {
  return (
    <Button asChild className="w-full sm:w-auto">
      <Link to="/organizations/new">
        <Plus aria-hidden="true" />
        Apply for an organization
      </Link>
    </Button>
  );
}

function JoinButton() {
  return (
    <Button asChild variant="outline" className="w-full sm:w-auto">
      <Link to="/organizations/join">Join an organization</Link>
    </Button>
  );
}

export function OrganizationsRoute() {
  const query = useMyOrganizations();

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading your organizations..." />;
  } else if (query.isError) {
    const denied = query.error instanceof ApiError && query.error.status === 403;
    body = denied ? (
      <PermissionDeniedState
        testId="organizations-permission-denied"
        description="You do not have permission to view your organizations."
      />
    ) : (
      <ErrorState
        testId="organizations-error"
        title="Could not load your organizations"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.items.length === 0) {
    body = (
      <EmptyState
        testId="organizations-empty"
        icon={Building2}
        title="You do not belong to any organization yet."
        description="Apply for a workspace. A Platform Administrator reviews each application."
        action={
          <div className="flex flex-col gap-2 sm:flex-row">
            <ApplyButton />
            <JoinButton />
          </div>
        }
      />
    );
  } else {
    body = (
      <ul className="grid gap-3">
        {query.data.items.map((organization) => (
          <li
            key={organization.id}
            className="relative flex flex-wrap items-center gap-4 rounded-lg sm:flex-nowrap border border-outline-variant bg-surface p-4 shadow-card transition-colors duration-state-change focus-within:ring-[3px] focus-within:ring-ring/30 hover:border-primary/30"
          >
            <span
              aria-hidden="true"
              className="hidden size-11 shrink-0 items-center justify-center rounded-md bg-primary-container text-on-primary-container sm:inline-flex"
            >
              <Building2 className="size-5" />
            </span>
            <div className="grid min-w-[10rem] flex-1 gap-1">
              <Link
                to={orgPath(organization.id)}
                className="text-title-md break-words text-on-surface outline-none after:absolute after:inset-0 after:content-['']"
              >
                {organization.name}
              </Link>
              <span className="font-mono text-mono-md break-all text-on-surface-variant">
                {organization.slug}
              </span>
            </div>
            <OrganizationStatusBadge
              status={organization.status}
              suffix={organization.is_owner ? " · Owner" : ""}
              className="shrink-0"
            />
            <ChevronRight
              aria-hidden="true"
              className="hidden size-5 shrink-0 text-on-surface-variant sm:block"
            />
          </li>
        ))}
      </ul>
    );
  }

  const showApply = query.isSuccess && query.data.items.length > 0;

  return (
    <AppShell>
      <div className="grid gap-6">
        <PageHeader
          title="Your organizations"
          description="Workspaces you belong to, with their review status."
          actions={
            <div className="flex flex-col gap-2 sm:flex-row">
              {showApply ? <ApplyButton /> : null}
              <JoinButton />
            </div>
          }
        />
        {body}
      </div>
    </AppShell>
  );
}
