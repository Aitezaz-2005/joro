import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";

import { AuthField, AuthLayout } from "@/components/auth-layout";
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
    <AuthLayout title="Sign in to Joro">
      {resetDone ? (
        <Alert role="status">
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
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <AuthField id="email" label="Email" error={errors.email?.message}>
          {(a11y) => <Input {...a11y} type="email" autoComplete="email" {...register("email")} />}
        </AuthField>
        <AuthField id="password" label="Password" error={errors.password?.message}>
          {(a11y) => (
            <PasswordField {...a11y} autoComplete="current-password" {...register("password")} />
          )}
        </AuthField>
        <Button type="submit" className="w-full" disabled={isSubmitting} aria-busy={isSubmitting}>
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="text-sm">
        <Link to="/forgot-password" className="underline">
          Forgot your password?
        </Link>
      </p>
      <p className="text-sm">
        New to Joro?{" "}
        <Link to="/sign-up" className="underline">
          Create an account
        </Link>
      </p>
    </AuthLayout>
  );
}
