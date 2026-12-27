import { useEffect } from "react";
import { Link, Outlet, useParams } from "react-router";

import { AppHeader } from "@/components/app-header";
import { OrganizationStatusScreen } from "@/components/organization-status-screen";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useMyOrganizations, useOrganization } from "@/lib/api/organizations";
import { useSession } from "@/lib/auth/session-store";
import { readStored, writeStored } from "@/lib/org/current-organization";
import type { OrganizationStatus } from "@/lib/org/transitions";

export function OrganizationLayoutRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const { session } = useSession();
  const userId = session?.user.id ?? null;
  const query = useOrganization(organizationId);
  const mine = useMyOrganizations();

  const notFound = query.error instanceof ApiError && query.error.status === 404;
  const notOperational =
    query.error instanceof ApiError &&
    query.error.status === 403 &&
    query.error.code === "organization_not_operational";
  const organization = query.data;

  // Current_Organization: remember a loaded organization, and drop a stale stored ID on 404.
  useEffect(() => {
    if (!userId || !organizationId) return;
    if (organization) {
      writeStored(userId, organization.id);
    } else if (notFound && readStored(userId) === organizationId) {
      writeStored(userId, null);
    }
  }, [userId, organizationId, organization, notFound]);

  let body;
  if (query.isPending) {
    body = (
      <p role="status" aria-live="polite" className="p-4">
        Loading...
      </p>
    );
  } else if (organization) {
    body =
      organization.status === "approved" ? (
        <Outlet />
      ) : (
        <OrganizationStatusScreen
          status={organization.status}
          organizationName={organization.name}
          reason={organization.status_reason}
        />
      );
  } else if (notOperational) {
    const listed = mine.data?.items.find((item) => item.id === organizationId);
    const status: Exclude<OrganizationStatus, "approved"> =
      listed && listed.status !== "approved" ? listed.status : "suspended";
    body = <OrganizationStatusScreen status={status} organizationName={listed?.name} />;
  } else if (notFound) {
    body = (
      <div
        className="mx-auto grid w-full max-w-xl gap-3 p-4 sm:p-8"
        data-testid="organization-not-found"
      >
        <Alert>
          <AlertTitle>Organization not found</AlertTitle>
          <AlertDescription>
            This organization does not exist or you do not have access to it.
          </AlertDescription>
        </Alert>
        <Button asChild variant="outline" className="w-full sm:w-auto">
          <Link to="/organizations">Back to organizations</Link>
        </Button>
      </div>
    );
  } else {
    body = (
      <div className="mx-auto w-full max-w-xl p-4 sm:p-8" data-testid="organization-error">
        <Alert variant="destructive">
          <AlertTitle>Could not load the organization</AlertTitle>
          <AlertDescription>
            <p>Check your connection and try again.</p>
            <Button type="button" variant="outline" size="sm" onClick={() => void query.refetch()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  return (
    <>
      <AppHeader />
      {body}
    </>
  );
}
