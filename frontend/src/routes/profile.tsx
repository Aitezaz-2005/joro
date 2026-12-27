import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AppHeader } from "@/components/app-header";
import { EmailVerificationNotice } from "@/components/email-verification-notice";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/errors";
import { RateLimitedError } from "@/lib/api/client";
import { useMe, useRequestDeactivation, useUpdateDisplayName } from "@/lib/api/me";
import { displayNameSchema } from "@/lib/auth/schemas";

const DEFAULT_RETRY_SECONDS = 60;
const GENERIC_ERROR = "Something went wrong. Try again.";

const formSchema = z.object({ displayName: displayNameSchema });
type FormValues = z.input<typeof formSchema>;

/** Seconds left until a rate-limited action may be tried again, or 0 when it is allowed. */
function useCooldown() {
  const [until, setUntil] = useState<number | null>(null);
  const [remaining, setRemaining] = useState(0);

  useEffect(() => {
    if (until === null) return;
    const tick = () => {
      const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      setRemaining(left);
      if (left === 0) setUntil(null);
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [until]);

  function start(seconds: number | null) {
    setUntil(Date.now() + (seconds ?? DEFAULT_RETRY_SECONDS) * 1000);
  }
  return { remaining, start };
}

function rateLimitText(seconds: number) {
  return `Too many requests. Try again in ${seconds} second${seconds === 1 ? "" : "s"}.`;
}

function DisplayNameForm({ current }: { current: string }) {
  const update = useUpdateDisplayName();
  const cooldown = useCooldown();
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const form = useForm<FormValues>({
    resolver: zodResolver(formSchema),
    defaultValues: { displayName: current },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    setSaved(false);
    try {
      const me = await update.mutateAsync(displayNameSchema.parse(values.displayName));
      form.reset({ displayName: me.display_name });
      setSaved(true);
    } catch (error) {
      if (error instanceof RateLimitedError) {
        cooldown.start(error.retryAfterSeconds);
      } else if (error instanceof ApiError && error.status === 422) {
        const fieldDetails = (error.details ?? []).filter((d) => d.loc.includes("display_name"));
        if (fieldDetails.length > 0) {
          form.setError("displayName", { message: fieldDetails.map((d) => d.msg).join(" ") });
        } else {
          setFormError("Check the display name and try again.");
        }
      } else {
        setFormError(GENERIC_ERROR);
      }
    }
  }

  const blocked = cooldown.remaining > 0;

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
        <FormField
          control={form.control}
          name="displayName"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Display name</FormLabel>
              <FormControl>
                <Input {...field} type="text" autoComplete="nickname" maxLength={200} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {blocked ? (
          <p role="alert" className="text-sm text-destructive">
            {rateLimitText(cooldown.remaining)}
          </p>
        ) : null}
        {formError ? (
          <p role="alert" className="text-sm text-destructive">
            {formError}
          </p>
        ) : null}
        {saved ? (
          <p role="status" className="text-sm">
            Display name saved.
          </p>
        ) : null}
        <Button type="submit" disabled={update.isPending || blocked} className="w-full sm:w-auto">
          {update.isPending ? "Saving..." : "Save display name"}
        </Button>
      </form>
    </Form>
  );
}

function DeactivationSection({ requested }: { requested: boolean }) {
  const deactivate = useRequestDeactivation();
  const cooldown = useCooldown();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (requested) {
    return (
      <Alert role="status" data-testid="deactivation-pending">
        <AlertTitle>Deactivation requested</AlertTitle>
        <AlertDescription>
          Your request is recorded and waiting for review. Your account stays usable until a
          Platform Administrator acts on it.
        </AlertDescription>
      </Alert>
    );
  }

  async function confirm() {
    setError(null);
    try {
      await deactivate.mutateAsync();
      setOpen(false);
    } catch (e) {
      if (e instanceof RateLimitedError) {
        cooldown.start(e.retryAfterSeconds);
      } else {
        setError(GENERIC_ERROR);
      }
    }
  }

  const blocked = cooldown.remaining > 0;

  return (
    <div className="grid gap-3">
      <p className="text-sm text-neutral-600">
        You can ask for your account to be deactivated. A Platform Administrator reviews the
        request.
      </p>
      {blocked ? (
        <p role="alert" className="text-sm text-destructive">
          {rateLimitText(cooldown.remaining)}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogTrigger asChild>
          <Button type="button" variant="outline" disabled={blocked} className="w-full sm:w-auto">
            Request account deactivation
          </Button>
        </AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Request account deactivation?</AlertDialogTitle>
            <AlertDialogDescription>
              Your request is recorded for review. Your account stays usable until a Platform
              Administrator acts on it.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deactivate.isPending}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={deactivate.isPending || blocked}
              onClick={(event) => {
                // Keep the dialog open until the request settles.
                event.preventDefault();
                void confirm();
              }}
            >
              {deactivate.isPending ? "Sending..." : "Request deactivation"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

export function ProfileRoute() {
  const me = useMe();

  let body;
  if (me.isPending) {
    body = (
      <p role="status" aria-live="polite">
        Loading your profile...
      </p>
    );
  } else if (me.isError) {
    body = (
      <Alert variant="destructive">
        <AlertTitle>Could not load your profile</AlertTitle>
        <AlertDescription>
          <p>Check your connection and try again.</p>
          <Button type="button" variant="outline" size="sm" onClick={() => void me.refetch()}>
            Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else {
    const profile = me.data;
    body = (
      <div className="grid gap-8">
        <section aria-labelledby="profile-heading" className="grid gap-3">
          <h1 id="profile-heading" className="text-2xl font-semibold">
            Profile
          </h1>
          <dl className="grid gap-1 text-sm">
            <dt className="font-medium">Display name</dt>
            <dd data-testid="profile-display-name">{profile.display_name}</dd>
            <dt className="mt-2 font-medium">Email</dt>
            <dd>{profile.email}</dd>
          </dl>
        </section>
        <section aria-labelledby="edit-heading" className="grid gap-3">
          <h2 id="edit-heading" className="text-lg font-semibold">
            Edit display name
          </h2>
          <DisplayNameForm current={profile.display_name} />
        </section>
        <section aria-labelledby="deactivation-heading" className="grid gap-3">
          <h2 id="deactivation-heading" className="text-lg font-semibold">
            Account deactivation
          </h2>
          <DeactivationSection requested={profile.deactivation_requested} />
        </section>
      </div>
    );
  }

  return (
    <>
      <AppHeader />
      <EmailVerificationNotice />
      <main className="mx-auto w-full max-w-xl p-4 sm:p-8">{body}</main>
    </>
  );
}
