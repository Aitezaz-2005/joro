import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";

import { AuthField, AuthLayout, AuthTextLink } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";
import { LoadingState } from "@/components/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { signOut, updatePassword } from "@/lib/auth/auth-client";
import { mapAuthError } from "@/lib/auth/errors";
import { resetPasswordSchema, type ResetPasswordInput } from "@/lib/auth/schemas";
import { useSession } from "@/lib/auth/session-store";

const SIGN_IN_ACTION = { label: "Sign in", to: "/sign-in" };

export function ResetPasswordRoute() {
  const { status } = useSession();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordInput>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirmPassword: "" },
    shouldFocusError: true,
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    const result = await updatePassword(values.password);
    if (!result.ok) {
      setFormError(mapAuthError(result.kind, "reset_update").text);
      return;
    }
    await signOut();
    await navigate("/sign-in?reset=success", { replace: true });
  });

  if (status === "loading") {
    return (
      <AuthLayout title="Reset your password" action={SIGN_IN_ACTION}>
        <LoadingState label="Checking your reset link…" className="justify-center" />
      </AuthLayout>
    );
  }

  if (status === "unauthenticated") {
    return (
      <AuthLayout title="Reset your password" action={SIGN_IN_ACTION}>
        <Alert variant="destructive">
          <AlertDescription>
            <p>
              This link is not valid or has expired.{" "}
              <AuthTextLink to="/forgot-password">Request a new link</AuthTextLink>
            </p>
          </AlertDescription>
        </Alert>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Choose a new password"
      description="You will sign in again with the new password."
      action={SIGN_IN_ACTION}
    >
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <form onSubmit={onSubmit} noValidate className="grid gap-4">
        <AuthField
          id="password"
          label="New password"
          hint="Use 12 to 72 characters."
          error={errors.password?.message}
        >
          {(a11y) => (
            <PasswordField {...a11y} autoComplete="new-password" {...register("password")} />
          )}
        </AuthField>
        <AuthField
          id="confirmPassword"
          label="Confirm new password"
          error={errors.confirmPassword?.message}
        >
          {(a11y) => (
            <PasswordField {...a11y} autoComplete="new-password" {...register("confirmPassword")} />
          )}
        </AuthField>
        <Button
          type="submit"
          size="lg"
          className="mt-1 w-full"
          disabled={isSubmitting}
          aria-busy={isSubmitting}
        >
          {isSubmitting ? "Saving…" : "Change password"}
        </Button>
      </form>
    </AuthLayout>
  );
}
