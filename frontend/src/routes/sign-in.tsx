import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate, useSearchParams } from "react-router";

import { AuthField, AuthLayout, AuthLinks, AuthTextLink } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { signIn } from "@/lib/auth/auth-client";
import { mapAuthError } from "@/lib/auth/errors";
import { safeReturnPath } from "@/lib/auth/return-path";
import { signInSchema, type SignInInput } from "@/lib/auth/schemas";

const DEFAULT_PATH = "/profile";

export function SignInRoute() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignInInput>({
    resolver: zodResolver(signInSchema),
    defaultValues: { email: "", password: "" },
    shouldFocusError: true,
  });

  const resetDone = params.get("reset") === "success";

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    const result = await signIn(values);
    if (!result.ok) {
      setFormError(mapAuthError(result.kind, "sign_in").text);
      return;
    }
    await navigate(safeReturnPath(params.get("next"), DEFAULT_PATH), { replace: true });
  });

  return (
    <AuthLayout
      title="Sign in to Joro"
      description="Welcome back. Sign in to reach your organizations."
      action={{ prompt: "New to Joro?", label: "Create account", to: "/sign-up" }}
    >
      {resetDone ? (
        <Alert role="status" variant="success">
          <AlertDescription>
            Your password has been changed. Sign in with your new password.
          </AlertDescription>
        </Alert>
      ) : null}
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <form onSubmit={onSubmit} noValidate className="grid gap-4">
        <AuthField id="email" label="Email" error={errors.email?.message}>
          {(a11y) => <Input {...a11y} type="email" autoComplete="email" {...register("email")} />}
        </AuthField>
        <AuthField id="password" label="Password" error={errors.password?.message}>
          {(a11y) => (
            <PasswordField {...a11y} autoComplete="current-password" {...register("password")} />
          )}
        </AuthField>
        <Button
          type="submit"
          size="lg"
          className="mt-1 w-full"
          disabled={isSubmitting}
          aria-busy={isSubmitting}
        >
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <AuthLinks>
        <AuthTextLink to="/forgot-password">Forgot your password?</AuthTextLink>
      </AuthLinks>
    </AuthLayout>
  );
}
