import type { ReactNode } from "react";
import { Link } from "react-router";

import { BrandMark } from "@/components/brand";
import { SiteFooter } from "@/components/site-footer";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

export interface AuthAction {
  /** Short sentence before the link, hidden on small screens. */
  prompt?: string;
  label: string;
  to: string;
}

export interface AuthLayoutProps {
  title: string;
  description?: ReactNode;
  /** The one header action, for example "Already have an account? Sign in". */
  action?: AuthAction;
  children: ReactNode;
}

/** Public frame for authentication screens: brand header, centered card, footer. Fits 320 px. */
export function AuthLayout({ title, description, action, children }: AuthLayoutProps) {
  return (
    <div className="flex min-h-svh flex-col bg-background bg-grid">
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-4 sm:px-6">
        <BrandMark />
        {action ? (
          <div className="flex min-w-0 items-center gap-3">
            {action.prompt ? (
              <span className="hidden text-body-md text-on-surface-variant sm:inline">
                {action.prompt}
              </span>
            ) : null}
            <Button asChild variant="outline" size="sm" className="h-10">
              <Link to={action.to}>{action.label}</Link>
            </Button>
          </div>
        ) : null}
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-8 sm:items-center sm:py-12">
        <div className="w-full max-w-md rounded-lg border border-outline-variant bg-surface p-6 shadow-raised sm:p-8">
          <div className="mb-6 grid gap-1 text-center">
            <h1 className="text-headline-lg text-on-surface">{title}</h1>
            {description ? (
              <p className="text-body-lg text-on-surface-variant">{description}</p>
            ) : null}
          </div>
          <div className="grid gap-4">{children}</div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}

/** Secondary link row under an auth form. */
export function AuthLinks({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-body-md text-on-surface-variant">
      {children}
    </div>
  );
}

/** Inline text link used inside the auth card. */
export function AuthTextLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link
      to={to}
      className="font-semibold text-primary underline-offset-4 outline-none hover:underline focus-visible:underline"
    >
      {children}
    </Link>
  );
}

export interface AuthFieldProps {
  id: string;
  label: string;
  error?: string;
  hint?: string;
  children: (props: {
    id: string;
    "aria-invalid": boolean;
    "aria-describedby": string | undefined;
  }) => ReactNode;
}

/** Label, control, optional hint, and error message wired with aria-describedby and aria-invalid. */
export function AuthField({ id, label, error, hint, children }: AuthFieldProps) {
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ");
  return (
    <div className="grid gap-2">
      <div className="flex items-baseline justify-between gap-2">
        <Label htmlFor={id}>{label}</Label>
        {hint ? (
          <p id={hintId} className="text-label-sm text-on-surface-variant">
            {hint}
          </p>
        ) : null}
      </div>
      {children({
        id,
        "aria-invalid": Boolean(error),
        "aria-describedby": describedBy || undefined,
      })}
      {error ? (
        <p id={errorId} className="text-body-md text-error">
          {error}
        </p>
      ) : null}
    </div>
  );
}
