import { z } from "zod";

import { RESERVED_SLUGS } from "./reserved-slugs";
import { DECISIONS, REASON_REQUIRED } from "./transitions";

export const NAME_MIN = 3;
export const NAME_MAX = 100;
export const DESCRIPTION_MAX = 1000;
export const REASON_MAX = 500;
export const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{2,48}$/;

/** Lowercases only ASCII A to Z (D-3). No trimming, no Unicode case mapping. */
export function normalizeSlug(raw: string): string {
  return raw.replace(/[A-Z]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 32));
}

export const slugSchema = z
  .string()
  .transform(normalizeSlug)
  .refine(
    (slug) => SLUG_PATTERN.test(slug),
    "Use 3 to 49 lowercase letters, digits, or hyphens, starting with a letter or digit.",
  )
  .refine((slug) => !RESERVED_SLUGS.has(slug), "This slug is reserved. Choose another.");

/** Length in Unicode code points, the way the Backend (Python and PostgreSQL) counts characters. */
function length(value: string): number {
  return Array.from(value).length;
}

const nameField = z
  .string()
  .trim()
  .refine((value) => length(value) >= NAME_MIN && length(value) <= NAME_MAX, {
    message: `Use ${NAME_MIN} to ${NAME_MAX} characters.`,
  })
  .refine((value) => !value.includes("\u0000"), { message: "Remove the NUL character." });

const descriptionField = z
  .string()
  .trim()
  .refine((value) => length(value) <= DESCRIPTION_MAX, {
    message: `Use at most ${DESCRIPTION_MAX} characters.`,
  })
  .refine((value) => !value.includes("\u0000"), { message: "Remove the NUL character." });

export const organizationApplicationSchema = z.object({
  name: nameField,
  slug: slugSchema,
  category_id: z.uuid("Choose a category."),
  description: descriptionField,
  currency: z.string().regex(/^[A-Z]{3}$/, "Use three uppercase letters, for example PKR."),
});

/** Settings accept only name and description, at least one of them. */
export const settingsSchema = z
  .object({
    name: nameField.optional(),
    description: descriptionField.optional(),
  })
  .refine((value) => value.name !== undefined || value.description !== undefined, {
    message: "Change at least one field.",
  });

export const decisionSchema = z
  .object({
    decision: z.enum(DECISIONS),
    reason: z
      .string()
      .trim()
      .min(1, "Enter a reason.")
      .refine((value) => length(value) <= REASON_MAX, {
        message: `Use at most ${REASON_MAX} characters.`,
      })
      .refine((value) => !value.includes("\u0000"), { message: "Remove the NUL character." })
      .optional(),
  })
  .refine((value) => !REASON_REQUIRED.has(value.decision) || value.reason !== undefined, {
    path: ["reason"],
    message: "Enter a reason.",
  });

export type OrganizationApplicationInput = z.input<typeof organizationApplicationSchema>;
export type OrganizationApplication = z.output<typeof organizationApplicationSchema>;
export type SettingsInput = z.infer<typeof settingsSchema>;
export type DecisionInput = z.infer<typeof decisionSchema>;
