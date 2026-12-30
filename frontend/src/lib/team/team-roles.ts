import type { Membership } from "@/lib/api/members";
import type { Role } from "@/lib/api/roles";

/**
 * The three UI roles of the Team page, mapped onto the existing backend roles
 * (docs/RBAC_MATRIX.md, section 3.1):
 * - Owner: the owner membership (`is_owner`). Holds no role rows. Never invited or assigned.
 * - Manager: the seeded `administrator` role template.
 * - Check-in Staff: the seeded `check_in_staff` role template (attendance only).
 */
export type TeamRole = "owner" | "manager" | "check_in_staff";
export type AssignableTeamRole = Exclude<TeamRole, "owner">;

export const TEAM_ROLE_LABEL: Record<TeamRole, string> = {
  owner: "Owner",
  manager: "Manager",
  check_in_staff: "Check-in Staff",
};

export const ASSIGNABLE_TEAM_ROLES: readonly AssignableTeamRole[] = ["manager", "check_in_staff"];

const TEMPLATE_FOR: Record<AssignableTeamRole, string> = {
  manager: "administrator",
  check_in_staff: "check_in_staff",
};

export type TeamRoleIds = Partial<Record<AssignableTeamRole, string>>;

/** Role IDs of the two assignable UI roles in this organization. */
export function teamRoleIds(roles: readonly Role[]): TeamRoleIds {
  const ids: TeamRoleIds = {};
  for (const key of ASSIGNABLE_TEAM_ROLES) {
    const found = roles.find((role) => role.template_key === TEMPLATE_FOR[key]);
    if (found) ids[key] = found.id;
  }
  return ids;
}

/**
 * The UI role of a member. Manager wins over Check-in Staff when both are held. A member with
 * neither (for example a custom role made while the paused roles editor was on) is `null`.
 */
export function teamRoleOf(member: Membership, ids: TeamRoleIds): TeamRole | null {
  if (member.is_owner) return "owner";
  const held = new Set(member.roles.map((role) => role.id));
  if (ids.manager && held.has(ids.manager)) return "manager";
  if (ids.check_in_staff && held.has(ids.check_in_staff)) return "check_in_staff";
  return null;
}

/** Plain sentences for the team errors the server can return. */
export function teamErrorMessage(code: string | undefined): string {
  switch (code) {
    case "owner_protected":
    case "owner_cannot_hold_roles":
      return "The Owner cannot be removed or given another role. An organization always keeps its Owner.";
    case "self_change_not_allowed":
      return "You cannot change your own role or remove yourself.";
    case "escalation_not_allowed":
      return "You cannot give or take away permissions you do not hold.";
    case "forbidden":
      return "You do not have permission to do that.";
    case "invitation_limit_reached":
      return "Too many open invitations. Revoke one first.";
    case "already_member":
    case "invitation_exists":
      return "This person is already in the team or already invited.";
    default:
      return "Something went wrong. Try again.";
  }
}
