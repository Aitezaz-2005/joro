import { cva, type VariantProps } from "class-variance-authority";
import type { ReactNode } from "react";

import { STATUS_LABELS } from "@/components/organization-status-screen";
import type { OrganizationStatus } from "@/lib/org/transitions";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex w-fit max-w-full items-center gap-1.5 rounded-full px-2.5 py-0.5 text-label-md whitespace-nowrap",
  {
    variants: {
      tone: {
        neutral: "bg-surface-container-high text-on-surface-variant",
        primary: "bg-primary-container text-on-primary-container",
        success: "bg-success-container text-on-success-container",
        warning: "bg-warning-container text-on-warning-container",
        error: "bg-error-container text-on-error-container",
        info: "bg-info-container text-on-info-container",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export type BadgeTone = NonNullable<VariantProps<typeof badgeVariants>["tone"]>;

/** Small pill label. Children stay plain text so they read as one string. */
export function StatusBadge({
  tone,
  children,
  className,
}: {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      data-slot="badge"
      data-tone={tone ?? "neutral"}
      className={cn(badgeVariants({ tone }), className)}
    >
      <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-current opacity-70" />
      <span className="truncate">{children}</span>
    </span>
  );
}

export const ORGANIZATION_STATUS_TONE: Readonly<Record<OrganizationStatus, BadgeTone>> = {
  pending: "warning",
  approved: "success",
  rejected: "error",
  suspended: "neutral",
};

/** Organization status pill. `label` overrides the default wording; `suffix` is appended. */
export function OrganizationStatusBadge({
  status,
  label,
  suffix,
  className,
}: {
  status: OrganizationStatus;
  label?: string;
  suffix?: string;
  className?: string;
}) {
  return (
    <StatusBadge tone={ORGANIZATION_STATUS_TONE[status]} className={className}>
      {label ?? STATUS_LABELS[status]}
      {suffix ?? ""}
    </StatusBadge>
  );
}
