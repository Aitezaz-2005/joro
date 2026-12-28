import { useState } from "react";
import { useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import {
  ConfirmDialog,
  FilterChips,
  MemberList,
  type MemberItemData,
  type FilterChipOption,
} from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import {
  useDecideMembership,
  useDirectory,
  useMembers,
  type Membership,
  type MembershipDecisionAction,
  type MembershipStatus,
} from "@/lib/api/members";
import { useMyAccess } from "@/lib/api/permissions";
import { rbacErrorMessage } from "@/lib/rbac/schemas";

const PAGE_SIZE = 20;

type StatusFilter = "all" | Extract<MembershipStatus, "active" | "suspended" | "removed" | "left">;
type TeamFilter = "all" | "core";

const STATUS_OPTIONS: readonly FilterChipOption<StatusFilter>[] = [
  { value: "all", label: "All" },
  { value: "active", label: "Active" },
  { value: "suspended", label: "Suspended" },
  { value: "removed", label: "Removed" },
  { value: "left", label: "Left" },
];

const TEAM_OPTIONS: readonly FilterChipOption<TeamFilter>[] = [
  { value: "all", label: "Everyone" },
  { value: "core", label: "Core team" },
];

const CONFIRM_COPY: Record<
  MembershipDecisionAction,
  { title: string; confirm: string; consequence: (name: string) => string; destructive: boolean }
> = {
  suspend: {
    title: "Suspend member",
    confirm: "Suspend",
    consequence: (name) =>
      `${name} will lose access to this organization until you reinstate them. Their roles are kept.`,
    destructive: true,
  },
  reinstate: {
    title: "Reinstate member",
    confirm: "Reinstate",
    consequence: (name) => `${name} will regain access with their existing roles.`,
    destructive: false,
  },
  remove: {
    title: "Remove member",
    confirm: "Remove",
    consequence: (name) =>
      `${name} will be removed from this organization and their roles will be deleted.`,
    destructive: true,
  },
  approve: {
    title: "Approve",
    confirm: "Approve",
    consequence: (name) => `${name} will become an active member.`,
    destructive: false,
  },
  reject: {
    title: "Reject",
    confirm: "Reject",
    consequence: (name) => `${name}'s application will be rejected.`,
    destructive: true,
  },
};

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

function Pager({
  offset,
  total,
  onChange,
}: {
  offset: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  if (total <= PAGE_SIZE) return null;
  const from = offset + 1;
  const to = Math.min(offset + PAGE_SIZE, total);
  return (
    <nav aria-label="Pagination" className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-body-md text-on-surface-variant">
        {from} to {to} of {total}
      </p>
      <div className="flex gap-2">
        <Button
          type="button"
          variant="outline"
          className="min-h-10 min-w-10"
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - PAGE_SIZE))}
        >
          Previous
        </Button>
        <Button
          type="button"
          variant="outline"
          className="min-h-10 min-w-10"
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => onChange(offset + PAGE_SIZE)}
        >
          Next
        </Button>
      </div>
    </nav>
  );
}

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

/** Display-name directory for callers without `members.view`. No email, no IDs. */
function DirectoryView({ organizationId }: { organizationId: string }) {
  const [offset, setOffset] = useState(0);
  const query = useDirectory(organizationId, { limit: PAGE_SIZE, offset });

  if (query.isPending) return <LoadingState label="Loading directory…" />;
  if (query.isError) {
    if (isForbidden(query.error)) {
      return <PermissionDeniedState testId="members-denied" />;
    }
    return (
      <ErrorState
        testId="members-error"
        title="Could not load the directory"
        onRetry={() => void query.refetch()}
      />
    );
  }

  const { items, total } = query.data;
  if (items.length === 0) {
    return <EmptyState testId="members-empty" title="No members to show yet." />;
  }
  return (
    <div className="grid gap-4">
      <ul aria-label="Directory" className="grid gap-2" data-testid="directory-list">
        {items.map((entry, index) => (
          <li
            key={`${offset + index}`}
            className="rounded-lg border border-outline-variant bg-surface p-4 text-title-md break-words text-on-surface"
          >
            {entry.display_name}
          </li>
        ))}
      </ul>
      <Pager offset={offset} total={total} onChange={setOffset} />
    </div>
  );
}

type PendingAction = { member: Membership; decision: MembershipDecisionAction };

function ManageView({
  organizationId,
  canManage,
  ownMembershipId,
}: {
  organizationId: string;
  canManage: boolean;
  ownMembershipId: string;
}) {
  const [status, setStatus] = useState<StatusFilter>("all");
  const [team, setTeam] = useState<TeamFilter>("all");
  const [offset, setOffset] = useState(0);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const query = useMembers(organizationId, {
    status: status === "all" ? undefined : status,
    core_team: team === "core" ? true : undefined,
    limit: PAGE_SIZE,
    offset,
  });
  const decide = useDecideMembership(organizationId);

  const filtered = status !== "all" || team !== "all";

  function clearFilters() {
    setStatus("all");
    setTeam("all");
    setOffset(0);
  }

  function confirm() {
    if (!pending) return;
    setActionError(null);
    decide.mutate(
      { membershipId: pending.member.id, decision: pending.decision },
      {
        onSuccess: () => setPending(null),
        onError: (error) => {
          setPending(null);
          setActionError(rbacErrorMessage(error instanceof ApiError ? error.code : null));
        },
      },
    );
  }

  function renderActions(item: MemberItemData) {
    if (!canManage || item.id === ownMembershipId) return null;
    const member = query.data?.items.find((m) => m.id === item.id);
    if (!member || member.is_owner) return null;
    const buttons: { decision: MembershipDecisionAction; label: string }[] = [];
    if (member.status === "active") {
      buttons.push(
        { decision: "suspend", label: "Suspend" },
        { decision: "remove", label: "Remove" },
      );
    } else if (member.status === "suspended") {
      buttons.push(
        { decision: "reinstate", label: "Reinstate" },
        { decision: "remove", label: "Remove" },
      );
    }
    return buttons.map((b) => (
      <Button
        key={b.decision}
        type="button"
        variant="outline"
        className="min-h-10 min-w-10"
        disabled={decide.isPending}
        aria-label={`${b.label} ${member.display_name}`}
        onClick={() => {
          setActionError(null);
          setPending({ member, decision: b.decision });
        }}
      >
        {b.label}
      </Button>
    ));
  }

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading members…" />;
  } else if (query.isError) {
    body = isForbidden(query.error) ? (
      <PermissionDeniedState testId="members-denied" />
    ) : (
      <ErrorState
        testId="members-error"
        title="Could not load members"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.items.length === 0) {
    body = (
      <EmptyState
        testId="members-empty"
        title="No members match this filter."
        action={
          filtered ? (
            <Button type="button" variant="outline" className="min-h-10" onClick={clearFilters}>
              Clear filter
            </Button>
          ) : undefined
        }
      />
    );
  } else {
    body = (
      <>
        <MemberList members={query.data.items.map(toItem)} renderActions={renderActions} />
        <Pager offset={offset} total={query.data.total} onChange={setOffset} />
      </>
    );
  }

  const copy = pending ? CONFIRM_COPY[pending.decision] : null;

  return (
    <div className="grid gap-4">
      <div className="grid gap-3">
        <FilterChips
          label="Filter by status"
          options={STATUS_OPTIONS}
          value={status}
          onChange={(value) => {
            setStatus(value);
            setOffset(0);
          }}
        />
        <FilterChips
          label="Filter by team"
          options={TEAM_OPTIONS}
          value={team}
          onChange={(value) => {
            setTeam(value);
            setOffset(0);
          }}
        />
      </div>
      {actionError ? (
        <p role="alert" className="text-body-md text-error">
          {actionError}
        </p>
      ) : null}
      {body}
      {pending && copy ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => {
            if (!open) setPending(null);
          }}
          title={copy.title}
          consequence={copy.consequence(pending.member.display_name)}
          confirmLabel={copy.confirm}
          destructive={copy.destructive}
          pending={decide.isPending}
          onConfirm={confirm}
        />
      ) : null}
    </div>
  );
}

export function MembersRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);

  let content;
  if (!organizationId || access.isPending) {
    content = <LoadingState label="Loading members…" />;
  } else if (access.isError) {
    content = isForbidden(access.error) ? (
      <PermissionDeniedState testId="members-denied" />
    ) : (
      <ErrorState
        testId="members-error"
        title="Could not check your access"
        onRetry={() => void access.refetch()}
      />
    );
  } else if (access.data.permissions.includes("members.view")) {
    content = (
      <ManageView
        organizationId={organizationId}
        canManage={access.data.permissions.includes("members.manage")}
        ownMembershipId={access.data.membership_id}
      />
    );
  } else {
    content = <DirectoryView organizationId={organizationId} />;
  }

  return (
    <div className="grid gap-6">
      <PageHeader titleId="members-heading" title="Members" />
      {content}
    </div>
  );
}
