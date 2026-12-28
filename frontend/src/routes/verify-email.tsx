import { useEffect, useState } from "react";

import { AuthLayout, AuthLinks, AuthTextLink } from "@/components/auth-layout";
import { LoadingState } from "@/components/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { refreshSession } from "@/lib/auth/auth-client";
import { useSession } from "@/lib/auth/session-store";

type Outcome = "checking" | "verified" | "guidance";

export function VerifyEmailRoute() {
  const { status } = useSession();
  const [refreshed, setOutcome] = useState<Outcome>("checking");
  const outcome: Outcome =
    status === "unauthenticated" ? "guidance" : status === "loading" ? "checking" : refreshed;

  useEffect(() => {
    if (status !== "authenticated") return;
    let active = true;
    void refreshSession().then((result) => {
      if (!active) return;
      const confirmed = result.ok && Boolean(result.data?.user.email_confirmed_at);
      setOutcome(confirmed ? "verified" : "guidance");
    });
    return () => {
      active = false;
    };
  }, [status]);

  if (outcome === "checking") {
    return (
      <AuthLayout title="Confirm your email">
        <LoadingState label="Checking your email confirmation…" className="justify-center" />
      </AuthLayout>
    );
  }

  if (outcome === "verified") {
    return (
      <AuthLayout title="Email confirmed">
        <Alert role="status" variant="success">
          <AlertDescription>Your email address is confirmed.</AlertDescription>
        </Alert>
        <AuthLinks>
          <AuthTextLink to="/profile">Continue to your profile</AuthTextLink>
        </AuthLinks>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Confirm your email">
      <Alert role="status" variant="info">
        <AlertDescription>
          We could not confirm your email yet. Open the latest link from your inbox or spam folder,
          or sign in to request a new one.
        </AlertDescription>
      </Alert>
      <AuthLinks>
        <AuthTextLink to="/sign-in">Go to sign in</AuthTextLink>
      </AuthLinks>
    </AuthLayout>
  );
}
