export type OrganizationStatus = "pending" | "approved" | "rejected" | "suspended";
export type Decision = "approve" | "reject" | "suspend" | "reinstate";

export const DECISIONS: readonly Decision[] = ["approve", "reject", "suspend", "reinstate"];

/** Copy of the backend `TRANSITIONS` map: decision to [required current status, new status]. */
export const TRANSITIONS: Readonly<
  Record<Decision, readonly [OrganizationStatus, OrganizationStatus]>
> = {
  approve: ["pending", "approved"],
  reject: ["pending", "rejected"],
  suspend: ["approved", "suspended"],
  reinstate: ["suspended", "approved"],
};

export const REASON_REQUIRED: ReadonlySet<Decision> = new Set<Decision>(["reject", "suspend"]);

/** Returns the new status, or null when the decision is not permitted from `current`. */
export function applyDecision(
  current: OrganizationStatus,
  decision: Decision,
): OrganizationStatus | null {
  const [from, to] = TRANSITIONS[decision];
  return from === current ? to : null;
}

/** Decisions the review screen may offer for a row in `status`. */
export function allowedDecisions(status: OrganizationStatus): Decision[] {
  return DECISIONS.filter((decision) => TRANSITIONS[decision][0] === status);
}
