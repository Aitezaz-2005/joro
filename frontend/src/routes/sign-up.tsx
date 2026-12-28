import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { AuthField, AuthLayout, AuthLinks, AuthTextLink } from "@/components/auth-layout";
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

const SIGN_IN_ACTION = { prompt: "Already have an account?", label: "Sign in", to: "/sign-in" };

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
      <AuthLayout
        title="Check your email"
        description="One more step before you can sign in."
        action={SIGN_IN_ACTION}
      >
        <Alert role="status" variant="info">
          <AlertDescription>{SIGN_UP_CONFIRMATION}</AlertDescription>
        </Alert>
        <AuthLinks>
          <AuthTextLink to="/sign-in">Back to sign in</AuthTextLink>
        </AuthLinks>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Create your Joro account"
      description="Apply for an organization workspace and manage it in one place."
      action={SIGN_IN_ACTION}
    >
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <form onSubmit={onSubmit} noValidate className="grid gap-4">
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
        <Button
          type="submit"
          size="lg"
          className="mt-1 w-full"
          disabled={isSubmitting}
          aria-busy={isSubmitting}
        >
          {isSubmitting ? "Creating account…" : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
