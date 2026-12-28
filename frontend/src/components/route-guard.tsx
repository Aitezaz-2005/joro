import type { ReactNode } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { safeReturnPath } from "@/lib/auth/return-path";
import { useSession } from "@/lib/auth/session-store";

// Re-exported so existing imports keep working. The implementations live in states.tsx.
export { ErrorState, LoadingState, PermissionDeniedState };

export const DEFAULT_SIGNED_IN_PATH = "/profile";

/** Full-page loading frame while the session is read. */
function SessionLoading() {
  return (
    <div className="flex min-h-svh items-center justify-center bg-background px-4">
      <LoadingState />
    </div>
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
  const { status, signedOutFrom } = useSession();
  const location = useLocation();

  if (status === "loading") {
    return <SessionLoading />;
  }
  if (status === "unauthenticated") {
    // A deliberate sign-out starts the next person from a clean page (spec 05b, Requirement 7).
    const here = location.pathname + location.search + location.hash;
    if (signedOutFrom === here) return <Navigate to="/sign-in" replace />;
    const next = encodeURIComponent(here);
    return <Navigate to={`/sign-in?next=${next}`} replace />;
  }
  if (permissionDenied) {
    return <PermissionDeniedState className="m-4 w-auto" />;
  }
  if (error) {
    return (
      <ErrorState
        className="m-4 w-auto"
        description="We could not load this page. Try again."
        onRetry={onRetry}
      />
    );
  }
  return <>{children ?? <Outlet />}</>;
}

/** Redirects authenticated users to the profile page. Shows public content otherwise. */
export function PublicOnly({ children }: { children?: ReactNode }) {
  const { status } = useSession();
  const location = useLocation();

  if (status === "loading") {
    return <SessionLoading />;
  }
  if (status === "authenticated") {
    const next = new URLSearchParams(location.search).get("next");
    return <Navigate to={safeReturnPath(next, DEFAULT_SIGNED_IN_PATH)} replace />;
  }
  return <>{children ?? <Outlet />}</>;
}
