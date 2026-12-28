import { z } from "zod";

/** Mirrors `backend/app/rbac/schemas.py` limits. */
export const ROLE_NAME_MIN = 2;
export const ROLE_NAME_MAX = 50;
export const ROLE_DESCRIPTION_MAX = 200;
export const MAX_ROLES_PER_INVITATION = 5;
export const INVITE_EMAIL_MAX = 254;
export const INVITE_EMAIL_PATTERN =
  /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/;

/**
 * The four permission codes the backend enforces in this stage. Navigation gating uses only
 * these. The other catalog codes are stored and shown, never used to hide or show a link.
 */
export const ENFORCED_PERMISSION_CODES = [
  "members.view",
  "members.manage",
  "team.invite",
  "roles.manage",
] as const;

export type EnforcedPermissionCode = (typeof ENFORCED_PERMISSION_CODES)[number];

/** Length in Unicode code points, the way the backend counts characters. */
function length(value: string): number {
  return Array.from(value).length;
}

const noNul = (value: string) => !value.includes("\u0000");

const roleNameField = z
  .string()
  .trim()
  .refine((v) => length(v) >= ROLE_NAME_MIN && length(v) <= ROLE_NAME_MAX, {
    message: `Use ${ROLE_NAME_MIN} to ${ROLE_NAME_MAX} characters.`,
  })
  .refine(noNul, { message: "Remove the NUL character." });

const roleDescriptionField = z
  .string()
  .trim()
  .refine((v) => length(v) <= ROLE_DESCRIPTION_MAX, {
    message: `Use at most ${ROLE_DESCRIPTION_MAX} characters.`,
  })
  .refine(noNul, { message: "Remove the NUL character." });

/**
 * Role form. Permission codes must come from the catalog fetched from `GET /permissions`,
 * so the schema is built from that list and never from a hard-coded one.
 */
export function createRoleFormSchema(catalogCodes: readonly string[]) {
  const allowed = new Set(catalogCodes);
  return z.object({
    name: roleNameField,
    description: roleDescriptionField,
    permission_codes: z
      .array(z.string())
      .refine((codes) => codes.every((code) => allowed.has(code)), {
        message: "Choose only permissions from the list.",
      })
      .refine((codes) => new Set(codes).size === codes.length, {
        message: "Each permission can be chosen once.",
      }),
  });
}

export type RoleFormInput = z.input<ReturnType<typeof createRoleFormSchema>>;
export type RoleFormValues = z.output<ReturnType<typeof createRoleFormSchema>>;

export const inviteEmailSchema = z
  .string()
  .trim()
  .toLowerCase()
  .refine((v) => v.length >= 3 && v.length <= INVITE_EMAIL_MAX && INVITE_EMAIL_PATTERN.test(v), {
    message: "Enter a valid email address.",
  });

export const invitationFormSchema = z.object({
  email: inviteEmailSchema,
  role_ids: z
    .array(z.uuid())
    .max(MAX_ROLES_PER_INVITATION, `Choose at most ${MAX_ROLES_PER_INVITATION} roles.`)
    .refine((ids) => new Set(ids).size === ids.length, {
      message: "Each role can be chosen once.",
    }),
});

export type InvitationFormInput = z.input<typeof invitationFormSchema>;
export type InvitationFormValues = z.output<typeof invitationFormSchema>;

/** The invitation token is 43 URL-safe characters (`secrets.token_urlsafe(32)`). */
export const invitationTokenSchema = z.string().regex(/^[A-Za-z0-9_-]{43}$/);

/** Plain-text messages for server error codes. Never rendered as HTML. */
const ERROR_MESSAGES: Readonly<Record<string, string>> = {
  not_found: "We could not find that item.",
  forbidden: "You do not have permission to do that.",
  organization_not_operational: "This organization is not active right now.",
  escalation_not_allowed: "You cannot grant permissions you do not hold.",
  self_change_not_allowed: "You cannot change your own membership or roles.",
  role_locked: "This role cannot be changed.",
  email_not_verified: "Verify your email address first.",
  owner_protected: "The organization owner cannot be changed this way.",
  owner_cannot_hold_roles: "The organization owner cannot hold roles.",
  invalid_transition: "That action is not allowed in the current status.",
  membership_not_active: "That membership is not active.",
  role_in_use: "Members still hold this role. Remove it from them first.",
  role_name_taken: "A role with that name already exists.",
  role_limit_reached: "This organization has reached its role limit.",
  invitation_exists: "A pending invitation already exists for that email.",
  invitation_limit_reached: "This organization has reached its pending invitation limit.",
  already_member: "You are already a member of this organization.",
  application_pending: "Your application is already pending.",
  membership_suspended: "Your membership is suspended.",
  membership_removed: "Your membership was removed. Contact the organization.",
};

export const GENERIC_ERROR_MESSAGE = "Something went wrong. Try again.";

/** Returns a plain-text message for an API error code, with a generic fallback. */
export function rbacErrorMessage(code: string | null | undefined): string {
  if (code && Object.prototype.hasOwnProperty.call(ERROR_MESSAGES, code)) {
    return ERROR_MESSAGES[code] as string;
  }
  return GENERIC_ERROR_MESSAGE;
}
