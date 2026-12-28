import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";

import { AppShell } from "@/components/app-shell";
import { EmailVerificationNotice } from "@/components/email-verification-notice";
import { PageHeader } from "@/components/page-header";
import { ErrorState, LoadingState } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { MY_ORGANIZATIONS_QUERY_KEY } from "@/lib/api/organizations";
import { orgPath } from "@/lib/org/paths";
import { GENERIC_ERROR_MESSAGE, invitationTokenSchema, rbacErrorMessage } from "@/lib/rbac/schemas";

/** One message for every 404 and for a missing or malformed link, so nothing is revealed. */
const INVALID_LINK_MESSAGE =
  "This invitation link cannot be used. It may have expired, been revoked, or already been used, or it was sent to a different account.";

type Outcome =
  | { kind: "idle" }
  | { kind: "pending" }
  | { kind: "invalid" }
  | { kind: "email_not_verified" }
  | { kind: "error"; message: string };

/**
 * Reads the token from the URL fragment and removes it from the address bar and the current
 * history entry. The token is kept in component state only: never in a URL, the query cache,
 * storage, or a log.
 */
function takeTokenFromFragment(): string | null {
  const fragment = window.location.hash.replace(/^#/, "");
  if (fragment === "") return null;
  const params = new URLSearchParams(fragment);
  const raw = params.get("token") ?? fragment;
  window.history.replaceState(
    window.history.state,
    "",
    `${window.location.pathname}${window.location.search}`,
  );
  const parsed = invitationTokenSchema.safeParse(raw);
  return parsed.success ? parsed.data : null;
}

export function InvitationAcceptRoute() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [token] = useState<string | null>(takeTokenFromFragment);
  const [outcome, setOutcome] = useState<Outcome>(
    token === null ? { kind: "invalid" } : { kind: "idle" },
  );
  const started = useRef(false);

  async function accept(value: string) {
    setOutcome({ kind: "pending" });
    try {
      // Called directly so the token is not stored in the mutation cache.
      const result = await apiFetch<{ organization_id: string }>("/invitations/accept", {
        method: "POST",
        body: { token: value },
      });
      void queryClient.invalidateQueries({ queryKey: MY_ORGANIZATIONS_QUERY_KEY });
      void navigate(orgPath(result.organization_id), { replace: true });
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setOutcome({ kind: "invalid" });
      } else if (error instanceof ApiError && error.code === "email_not_verified") {
        setOutcome({ kind: "email_not_verified" });
      } else {
        setOutcome({
          kind: "error",
          message: error instanceof ApiError ? rbacErrorMessage(error.code) : GENERIC_ERROR_MESSAGE,
        });
      }
    }
  }

  useEffect(() => {
    if (token === null || started.current) return;
    started.current = true;
    void accept(token);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once for the one-time token
  }, []);

  let body;
  switch (outcome.kind) {
    case "idle":
    case "pending":
      body = <LoadingState label="Accepting your invitation..." />;
      break;
    case "email_not_verified":
      body = (
        <div className="grid gap-4" data-testid="accept-email-not-verified">
          <Alert variant="warning">
            <AlertTitle>Verify your email first</AlertTitle>
            <AlertDescription>
              <p>
                Confirm your email address, then open the invitation link again. The invitation
                stays valid until it expires.
              </p>
            </AlertDescription>
          </Alert>
          <EmailVerificationNotice />
        </div>
      );
      break;
    case "invalid":
      body = (
        <Alert variant="destructive" data-testid="accept-invalid">
          <AlertTitle>Invitation not available</AlertTitle>
          <AlertDescription>
            <p>{INVALID_LINK_MESSAGE}</p>
            <Button asChild variant="outline" size="sm">
              <Link to="/organizations">Go to your organizations</Link>
            </Button>
          </AlertDescription>
        </Alert>
      );
      break;
    case "error":
      body = (
        <ErrorState
          testId="accept-error"
          title="Could not accept the invitation"
          description={outcome.message}
          onRetry={token === null ? undefined : () => void accept(token)}
        />
      );
      break;
  }

  return (
    <AppShell>
      <div className="grid gap-6">
        <PageHeader
          title="Accept invitation"
          description="Join an organization with the invitation sent to your account."
        />
        {body}
      </div>
    </AppShell>
  );
}
