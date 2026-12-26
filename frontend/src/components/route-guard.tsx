import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { safeReturnPath } from "@/lib/auth/return-path";
import { useSession } from "@/lib/auth/session-store";

export const DEFAULT_SIGNED_IN_PATH = "/profile";

export function LoadingState() {
  return (
    <div role="status" aria-live="polite" className="p-6 text-sm">
      Loading…
    </div>
  );
}

export function ErrorState({ onRetry }: { onRetry?: () => void }) {
  return (
    <Alert variant="destructive" className="m-4 w-auto">
      <AlertTitle>Something went wrong</AlertTitle>
      <AlertDescription>
        <p>We could not load this page. Try again.</p>
        {onRetry ? (
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}

export function PermissionDeniedState() {
  return (
    <Alert variant="destructive" className="m-4 w-auto">
      <AlertTitle>Access denied</AlertTitle>
      <AlertDescription>
        <p>You do not have permission to view this page.</p>
      </AlertDescription>
    </Alert>
  );
}

export interface RequireAuthProps {
  children?: ReactNode;
  /** Set when a loader reports that the signed-in user may not view this route. */
  permissionDenied?: boolean;
  /** Set when a loader failed. Shows the error state instead of the content. */
  error?: boolean;
  onRetry?: () => void;
}

/** Renders children (or the nested route) only for an authenticated session. */
export function RequireAuth({ children, permissionDenied, error, onRetry }: RequireAuthProps) {
  const { status } = useSession();
  const location = useLocation();

  if (status === "loading") {
    return <LoadingState />;
  }
  if (status === "unauthenticated") {
    const next = encodeURIComponent(location.pathname + location.search + location.hash);
    return <Navigate to={`/sign-in?next=${next}`} replace />;
  }
  if (permissionDenied) {
    return <PermissionDeniedState />;
  }
  if (error) {
    return <ErrorState onRetry={onRetry} />;
  }
  return <>{children ?? <Outlet />}</>;
}

/** Redirects authenticated users to the profile page. Shows public content otherwise. */
export function PublicOnly({ children }: { children?: ReactNode }) {
  const { status } = useSession();
  const location = useLocation();

  if (status === "loading") {
    return <LoadingState />;
  }
  if (status === "authenticated") {
    const next = new URLSearchParams(location.search).get("next");
    return <Navigate to={safeReturnPath(next, DEFAULT_SIGNED_IN_PATH)} replace />;
  }
  return <>{children ?? <Outlet />}</>;
}
