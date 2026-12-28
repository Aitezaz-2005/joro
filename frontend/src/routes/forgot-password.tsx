import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { AuthField, AuthLayout, AuthLinks, AuthTextLink } from "@/components/auth-layout";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { requestPasswordReset } from "@/lib/auth/auth-client";
import { mapAuthError } from "@/lib/auth/errors";
import { forgotPasswordSchema, type ForgotPasswordInput } from "@/lib/auth/schemas";

/** Shown for every accepted request so account existence is not revealed. */
export const FORGOT_PASSWORD_CONFIRMATION =
  "If an account exists for this email, we sent a link to reset the password. Check your inbox and spam folder.";

export function ForgotPasswordRoute() {
  const [formError, setFormError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ForgotPasswordInput>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" },
    shouldFocusError: true,
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    const result = await requestPasswordReset(values.email);
    if (!result.ok) {
      setFormError(mapAuthError(result.kind, "reset_request").text);
      return;
    }
    setDone(true);
  });

  return (
    <AuthLayout
      title="Reset your password"
      description="Enter your email and we will send you a link to choose a new password."
      action={{ prompt: "Remembered it?", label: "Sign in", to: "/sign-in" }}
    >
      {done ? (
        <Alert role="status" variant="info">
          <AlertDescription>{FORGOT_PASSWORD_CONFIRMATION}</AlertDescription>
        </Alert>
      ) : (
        <>
          {formError ? (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}
          <form onSubmit={onSubmit} noValidate className="grid gap-4">
            <AuthField id="email" label="Email" error={errors.email?.message}>
              {(a11y) => (
                <Input {...a11y} type="email" autoComplete="email" {...register("email")} />
              )}
            </AuthField>
            <Button
              type="submit"
              size="lg"
              className="mt-1 w-full"
              disabled={isSubmitting}
              aria-busy={isSubmitting}
            >
              {isSubmitting ? "Sending…" : "Send reset link"}
            </Button>
          </form>
        </>
      )}
      <AuthLinks>
        <AuthTextLink to="/sign-in">Back to sign in</AuthTextLink>
      </AuthLinks>
    </AuthLayout>
  );
}
