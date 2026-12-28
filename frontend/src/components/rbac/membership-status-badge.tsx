import { StatusBadge, type BadgeTone } from "@/components/status-badge";

export type MembershipStatus = "pending" | "active" | "rejected" | "suspended" | "left" | "removed";

export const MEMBERSHIP_STATUS_TONE: Readonly<Record<MembershipStatus, BadgeTone>> = {
  pending: "warning",
  active: "success",
  rejected: "error",
  suspended: "neutral",
  left: "neutral",
  removed: "error",
};

export const MEMBERSHIP_STATUS_LABELS: Readonly<Record<MembershipStatus, string>> = {
  pending: "Pending",
  active: "Active",
  rejected: "Rejected",
  suspended: "Suspended",
  left: "Left",
  removed: "Removed",
};

/** Membership status pill. The text label carries the meaning, colour is secondary. */
export function MembershipStatusBadge({
  status,
  className,
}: {
  status: MembershipStatus;
  className?: string;
}) {
  return (
    <StatusBadge tone={MEMBERSHIP_STATUS_TONE[status]} className={className}>
      {MEMBERSHIP_STATUS_LABELS[status]}
    </StatusBadge>
  );
}
