import { useState } from "react";
import { useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { MemberList, PermissionGate, type MemberItemData } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { RateLimitedError } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useDecideMembership, useMembers, type Membership } from "@/lib/api/members";
import { useMyAccess } from "@/lib/api/permissions";
import { rbacErrorMessage } from "@/lib/rbac/schemas";

const PAGE_SIZE = 20;

function toItem(member: Membership): MemberItemData {
  return {
    id: member.id,
    displayName: member.display_name,
    email: member.email,
    status: member.status,
    roles: member.roles,
    joinedAt: member.joined_at,
  };
}

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

function decisionErrorText(error: unknown): string {
  if (error instanceof RateLimitedError) return "Too many requests. Try again shortly.";
  if (error instanceof ApiError) {
    if (error.status === 403) return "You do not have permission to decide applications.";
    if (error.status === 404) return "This application no longer exists. The list was refreshed.";
    return rbacErrorMessage(error.code);
  }
  return rbacErrorMessage(null);
}

function ApplicationsList({ organizationId }: { organizationId: string }) {
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const query = useMembers(organizationId, { status: "pending", limit: PAGE_SIZE, offset });
  const decide = useDecideMembership(organizationId);

  if (query.isPending) return <LoadingState label="Loading applications..." />;
  if (query.isError) {
    if (isForbidden(query.error)) {
      return <PermissionDeniedState testId="applications-denied" />;
    }
    return (
      <ErrorState
        testId="applications-error"
        title="Could not load applications"
        onRetry={() => void query.refetch()}
      />
    );
  }

  const { items, total } = query.data;
  if (items.length === 0 && offset > 0) {
    // The last page emptied after a decision. Step back one page.
    setOffset(Math.max(0, offset - PAGE_SIZE));
  }

  function onDecide(member: MemberItemData, decision: "approve" | "reject") {
    setNotice(null);
    decide.mutate(
      { membershipId: member.id, decision },
      {
        onSuccess: () =>
          setNotice({
            kind: "ok",
            text: `${member.displayName} was ${decision === "approve" ? "approved" : "rejected"}.`,
          }),
        onError: (error) => setNotice({ kind: "error", text: decisionErrorText(error) }),
      },
    );
  }

  const busyId = decide.isPending ? decide.variables?.membershipId : undefined;

  return (
    <div className="grid gap-4">
      {notice ? (
        <p
          role={notice.kind === "error" ? "alert" : "status"}
          className={
            notice.kind === "error" ? "text-body-md text-error" : "text-body-md text-success"
          }
        >
          {notice.text}
        </p>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          testId="applications-empty"
          title="No pending applications"
          description="New requests to join this organization appear here."
        />
      ) : (
        <MemberList
          label="Pending applications"
          members={items.map(toItem)}
          renderActions={(member) => (
            <>
              <Button
                type="button"
                className="min-h-10 min-w-10"
                disabled={decide.isPending}
                aria-busy={busyId === member.id || undefined}
                onClick={() => onDecide(member, "approve")}
              >
                {busyId === member.id && decide.variables?.decision === "approve"
                  ? "Approving..."
                  : "Approve"}
                <span className="sr-only"> {member.displayName}</span>
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-10 min-w-10"
                disabled={decide.isPending}
                aria-busy={busyId === member.id || undefined}
                onClick={() => onDecide(member, "reject")}
              >
                {busyId === member.id && decide.variables?.decision === "reject"
                  ? "Rejecting..."
                  : "Reject"}
                <span className="sr-only"> {member.displayName}</span>
              </Button>
            </>
          )}
        />
      )}

      {total > PAGE_SIZE ? (
        <nav aria-label="Applications pages" className="flex items-center justify-between gap-2">
          <Button
            type="button"
            variant="outline"
            className="min-h-10 min-w-10"
            disabled={offset === 0 || query.isFetching}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            Previous
          </Button>
          <span className="text-body-md text-on-surface-variant">
            {offset + 1} to {Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <Button
            type="button"
            variant="outline"
            className="min-h-10 min-w-10"
            disabled={offset + PAGE_SIZE >= total || query.isFetching}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Next
          </Button>
        </nav>
      ) : null}
    </div>
  );
}

/** Pending membership applications. Approve and reject need `members.manage`. */
export function MembershipApplicationsRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);

  if (!organizationId) {
    return <ErrorState title="Could not load applications" />;
  }

  const allowed =
    access.data !== undefined &&
    (access.data.is_owner || access.data.permissions.includes("members.manage"));

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="applications-heading"
        title="Applications"
        description="Approve or reject people who asked to join this organization."
      />
      <PermissionGate
        allowed={allowed}
        isLoading={access.isPending}
        isError={access.isError}
        onRetry={() => void access.refetch()}
      >
        <ApplicationsList organizationId={organizationId} />
      </PermissionGate>
    </div>
  );
}
