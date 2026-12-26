import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";

import { AuthField, AuthLayout } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { signUp } from "@/lib/auth/auth-client";
import { mapAuthError } from "@/lib/auth/errors";
import { signUpSchema, type SignUpInput } from "@/lib/auth/schemas";

/** Shown for every accepted sign-up so account existence is not revealed. */
export const SIGN_UP_CONFIRMATION =
  "If this email can be used, we sent a message with a link to confirm it. Check your inbox and spam folder.";

export function SignUpRoute() {
  const [formError, setFormError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignUpInput>({
    resolver: zodResolver(signUpSchema),
    defaultValues: { email: "", password: "" },
    shouldFocusError: true,
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    const result = await signUp(values);
    if (!result.ok && result.kind !== "user_exists") {
      setFormError(mapAuthError(result.kind, "sign_up").text);
      return;
    }
    setDone(true);
  });

  if (done) {
    return (
      <AuthLayout title="Check your email">
        <Alert role="status">
          <AlertDescription>{SIGN_UP_CONFIRMATION}</AlertDescription>
        </Alert>
        <p className="text-sm">
          <Link to="/sign-in" className="underline">
            Back to sign in
          </Link>
        </p>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Create your Joro account">
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <AuthField id="email" label="Email" error={errors.email?.message}>
          {(a11y) => <Input {...a11y} type="email" autoComplete="email" {...register("email")} />}
        </AuthField>
        <AuthField
          id="password"
          label="Password"
          hint="Use 12 to 72 characters."
          error={errors.password?.message}
        >
          {(a11y) => (
            <PasswordField {...a11y} autoComplete="new-password" {...register("password")} />
          )}
        </AuthField>
        <Button type="submit" className="w-full" disabled={isSubmitting} aria-busy={isSubmitting}>
          {isSubmitting ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="text-sm">
        Already have an account?{" "}
        <Link to="/sign-in" className="underline">
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
