import type { ReactNode } from "react";

import { MembershipStatusBadge, type MembershipStatus } from "./membership-status-badge";
import { cn } from "@/lib/utils";

export interface MemberItemData {
  id: string;
  displayName: string;
  /** Shown only when the response contains it. */
  email?: string | null;
  status: MembershipStatus;
  roles?: readonly { id: string; name: string }[];
  /** ISO timestamp. */
  joinedAt?: string | null;
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** One member. Stacked below 768 px, a grid row from 768 px. */
export function MemberItem({ member, actions }: { member: MemberItemData; actions?: ReactNode }) {
  const joined = member.joinedAt ? formatDate(member.joinedAt) : "";
  const roles = member.roles ?? [];
  return (
    <li
      data-testid="member-item"
      className={cn(
        "grid gap-3 rounded-lg border border-outline-variant bg-surface p-4",
        "md:grid-cols-[minmax(0,2fr)_auto_minmax(0,2fr)_auto_auto] md:items-center",
      )}
    >
      <div className="min-w-0">
        <p className="font-display text-title-md break-words text-on-surface">
          {member.displayName}
        </p>
        {member.email ? (
          <p className="text-body-md break-words text-on-surface-variant">{member.email}</p>
        ) : null}
      </div>
      <MembershipStatusBadge status={member.status} />
      <div className="min-w-0">
        {roles.length > 0 ? (
          <ul aria-label="Roles" className="flex flex-wrap gap-1.5">
            {roles.map((role) => (
              <li
                key={role.id}
                className="max-w-full rounded-md bg-surface-container px-2 py-0.5 text-label-md break-words text-on-surface-variant"
              >
                {role.name}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <p className="text-body-md text-on-surface-variant">{joined ? `Joined ${joined}` : ""}</p>
      {actions ? <div className="flex flex-wrap gap-2 md:justify-end">{actions}</div> : null}
    </li>
  );
}

/** List of members. Per-item actions come from `renderActions`. */
export function MemberList({
  members,
  renderActions,
  label = "Members",
  className,
}: {
  members: readonly MemberItemData[];
  renderActions?: (member: MemberItemData) => ReactNode;
  label?: string;
  className?: string;
}) {
  return (
    <ul aria-label={label} className={cn("grid gap-3", className)}>
      {members.map((member) => (
        <MemberItem key={member.id} member={member} actions={renderActions?.(member)} />
      ))}
    </ul>
  );
}
