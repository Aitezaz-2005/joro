import { Inbox, LoaderCircle, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Polite live region with a spinner. The label is the accessible text. */
export function LoadingState({
  label = "Loading…",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn("flex items-center gap-3 py-4 text-body-md text-on-surface-variant", className)}
    >
      <LoaderCircle aria-hidden="true" className="size-5 shrink-0 animate-spin text-primary" />
      <span>{label}</span>
    </div>
  );
}

export interface EmptyStateProps {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  icon?: LucideIcon;
  testId?: string;
  className?: string;
}

/** Dashed panel for a list with no items. */
export function EmptyState({
  title,
  description,
  action,
  icon: Icon = Inbox,
  testId,
  className,
}: EmptyStateProps) {
  return (
    <div
      data-testid={testId}
      className={cn(
        "flex flex-col items-center gap-3 rounded-lg border border-dashed border-outline-variant bg-surface px-6 py-12 text-center",
        className,
      )}
    >
      <span className="inline-flex size-12 items-center justify-center rounded-md bg-primary-container text-on-primary-container">
        <Icon aria-hidden="true" className="size-6" />
      </span>
      <p className="font-display text-title-lg text-on-surface">{title}</p>
      {description ? (
        <p className="max-w-md text-body-md text-on-surface-variant">{description}</p>
      ) : null}
      {action ? <div className="mt-1 flex w-full justify-center sm:w-auto">{action}</div> : null}
    </div>
  );
}

export interface ErrorStateProps {
  title?: ReactNode;
  description?: ReactNode;
  onRetry?: () => void;
  testId?: string;
  className?: string;
}

/** Failed load, with a retry button when `onRetry` is given. */
export function ErrorState({
  title = "Something went wrong",
  description = "Check your connection and try again.",
  onRetry,
  testId,
  className,
}: ErrorStateProps) {
  return (
    <Alert variant="destructive" data-testid={testId} className={className}>
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{description}</p>
        {onRetry ? (
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}

export interface PermissionDeniedStateProps {
  title?: ReactNode;
  description?: ReactNode;
  testId?: string;
  className?: string;
}

/** The API answered 403: the caller may not see this. */
export function PermissionDeniedState({
  title = "Access denied",
  description = "You do not have permission to view this page.",
  testId,
  className,
}: PermissionDeniedStateProps) {
  return (
    <Alert variant="warning" data-testid={testId} className={className}>
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{description}</p>
      </AlertDescription>
    </Alert>
  );
}
