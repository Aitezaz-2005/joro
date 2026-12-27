import { useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { resendConfirmation } from "@/lib/auth/auth-client";
import { mapAuthError } from "@/lib/auth/errors";
import { useSession } from "@/lib/auth/session-store";

const CONFIRMATION_TEXT =
  "If a confirmation email is still needed, we have sent a new one. Check your spam folder too.";

type ResendState = "idle" | "pending" | "sent" | "rate_limited";

/** Persistent notice shown while the signed-in user's email is unverified. */
export function EmailVerificationNotice() {
  const { status, session, emailVerified } = useSession();
  const [state, setState] = useState<ResendState>("idle");

  if (status !== "authenticated" || emailVerified) {
    return null;
  }
  const email = session?.user.email;

  async function resend() {
    if (!email) return;
    setState("pending");
    const result = await resendConfirmation(email);
    // Only a rate-limit error is distinguishable; every other outcome shows the same message.
    setState(!result.ok && result.kind === "rate_limited" ? "rate_limited" : "sent");
  }

  return (
    <Alert role="status" className="m-4 w-auto">
      <AlertTitle>Verify your email</AlertTitle>
      <AlertDescription>
        <p>
          Confirm your email address using the link we sent you. Check your spam folder if you
          cannot find it.
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={state === "pending"}
          onClick={resend}
        >
          Resend confirmation email
        </Button>
        <p aria-live="polite">
          {state === "sent" ? CONFIRMATION_TEXT : null}
          {state === "rate_limited" ? mapAuthError("rate_limited", "verify").text : null}
        </p>
      </AlertDescription>
    </Alert>
  );
}
