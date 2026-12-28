import { SearchX } from "lucide-react";
import { useEffect } from "react";
import { Link, Outlet, useParams } from "react-router";

import { AppShell } from "@/components/app-shell";
import { OrganizationStatusScreen } from "@/components/organization-status-screen";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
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
    body = <LoadingState label="Loading..." />;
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
    // The same screen for unknown and foreign organizations: it reveals nothing about either.
    body = (
      <EmptyState
        testId="organization-not-found"
        icon={SearchX}
        title="Organization not found"
        description="This organization does not exist or you do not have access to it."
        action={
          <Button asChild variant="outline" className="w-full sm:w-auto">
            <Link to="/organizations">Back to organizations</Link>
          </Button>
        }
        className="mx-auto max-w-xl"
      />
    );
  } else {
    body = (
      <ErrorState
        testId="organization-error"
        title="Could not load the organization"
        onRetry={() => void query.refetch()}
        className="mx-auto max-w-xl"
      />
    );
  }

  return <AppShell>{body}</AppShell>;
}
