import { Link } from "react-router";

import { AppHeader } from "@/components/app-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useMyOrganizations } from "@/lib/api/organizations";
import { orgPath } from "@/lib/org/paths";
import type { OrganizationStatus } from "@/lib/org/transitions";

const STATUS_LABEL: Record<OrganizationStatus, string> = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  suspended: "Suspended",
};

export function OrganizationsRoute() {
  const query = useMyOrganizations();

  let body;
  if (query.isPending) {
    body = (
      <p role="status" aria-live="polite">
        Loading your organizations...
      </p>
    );
  } else if (query.isError) {
    const denied = query.error instanceof ApiError && query.error.status === 403;
    body = denied ? (
      <Alert variant="destructive" data-testid="organizations-permission-denied">
        <AlertTitle>Access denied</AlertTitle>
        <AlertDescription>You do not have permission to view your organizations.</AlertDescription>
      </Alert>
    ) : (
      <Alert variant="destructive" data-testid="organizations-error">
        <AlertTitle>Could not load your organizations</AlertTitle>
        <AlertDescription>
          <p>Check your connection and try again.</p>
          <Button type="button" variant="outline" size="sm" onClick={() => void query.refetch()}>
            Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else if (query.data.items.length === 0) {
    body = (
      <div className="grid gap-3" data-testid="organizations-empty">
        <p>You do not belong to any organization yet.</p>
        <Button asChild className="w-full sm:w-auto">
          <Link to="/organizations/new">Apply for an organization</Link>
        </Button>
      </div>
    );
  } else {
    body = (
      <ul className="grid gap-2">
        {query.data.items.map((organization) => (
          <li
            key={organization.id}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3"
          >
            <div className="min-w-0">
              <Link
                to={orgPath(organization.id)}
                className="break-words font-medium underline-offset-4 hover:underline"
              >
                {organization.name}
              </Link>
              <p className="text-sm text-neutral-600">
                {STATUS_LABEL[organization.status]}
                {organization.is_owner ? " · Owner" : ""}
              </p>
            </div>
          </li>
        ))}
      </ul>
    );
  }

  const showApply = query.isSuccess && query.data.items.length > 0;

  return (
    <>
      <AppHeader />
      <main className="mx-auto w-full max-w-2xl p-4 sm:p-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-2xl font-semibold">Your organizations</h1>
          {showApply ? (
            <Button asChild variant="outline" size="sm">
              <Link to="/organizations/new">Apply for an organization</Link>
            </Button>
          ) : null}
        </div>
        {body}
      </main>
    </>
  );
}
