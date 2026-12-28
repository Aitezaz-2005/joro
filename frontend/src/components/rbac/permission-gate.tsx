import type { ReactNode } from "react";

import { ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";

/**
 * Convenience gate for route content. The caller passes the result of the access
 * query. This is not authorization: the API enforces every permission.
 */
export function PermissionGate({
  allowed,
  isLoading = false,
  isError = false,
  onRetry,
  denied = "state",
  children,
}: {
  allowed: boolean;
  isLoading?: boolean;
  isError?: boolean;
  onRetry?: () => void;
  /** `state` renders PermissionDeniedState, `hide` renders nothing. */
  denied?: "state" | "hide";
  children: ReactNode;
}) {
  if (isLoading) return <LoadingState label="Checking your access…" />;
  if (isError) {
    return (
      <ErrorState
        title="Could not check your access"
        description="Try again in a moment."
        onRetry={onRetry}
      />
    );
  }
  if (allowed) return <>{children}</>;
  return denied === "state" ? <PermissionDeniedState /> : null;
}
