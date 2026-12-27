import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useParams } from "react-router";

import { STATUS_LABELS } from "@/components/organization-status-screen";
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
import { Textarea } from "@/components/ui/textarea";
import { RateLimitedError } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useOrganization, useUpdateOrganization } from "@/lib/api/organizations";
import { DESCRIPTION_MAX, NAME_MAX, settingsSchema, type SettingsInput } from "@/lib/org/schemas";

type SettingsValues = { name: string; description: string };

function SettingsForm({
  organizationId,
  initial,
}: {
  organizationId: string;
  initial: SettingsValues;
}) {
  const update = useUpdateOrganization(organizationId);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const form = useForm<SettingsInput, unknown, SettingsInput>({
    resolver: zodResolver(settingsSchema),
    defaultValues: initial,
  });

  async function onSubmit(values: SettingsInput) {
    setMessage(null);
    try {
      // Only name and description are ever sent.
      const saved = await update.mutateAsync({
        name: values.name,
        description: values.description,
      });
      form.reset({ name: saved.name, description: saved.description });
      setMessage({ kind: "ok", text: "Settings saved." });
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        setMessage({ kind: "error", text: "You do not have permission to change these settings." });
      } else if (error instanceof RateLimitedError) {
        setMessage({ kind: "error", text: "Too many requests. Try again shortly." });
      } else {
        setMessage({ kind: "error", text: "Could not save settings. Try again." });
      }
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
        <FormField
          control={form.control}
          name="name"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Name</FormLabel>
              <FormControl>
                <Input {...field} type="text" maxLength={NAME_MAX} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        <FormField
          control={form.control}
          name="description"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Description</FormLabel>
              <FormControl>
                <Textarea {...field} rows={4} maxLength={DESCRIPTION_MAX} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
        {message ? (
          <p
            role={message.kind === "error" ? "alert" : "status"}
            className={message.kind === "error" ? "text-sm text-destructive" : "text-sm"}
          >
            {message.text}
          </p>
        ) : null}
        <Button type="submit" disabled={update.isPending} className="w-full sm:w-auto">
          {update.isPending ? "Saving..." : "Save settings"}
        </Button>
      </form>
    </Form>
  );
}

export function OrganizationHomeRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const query = useOrganization(organizationId);

  if (query.isPending) {
    return (
      <p role="status" aria-live="polite" className="p-4">
        Loading...
      </p>
    );
  }
  if (query.isError || !organizationId) {
    return (
      <main className="mx-auto w-full max-w-2xl p-4 sm:p-8">
        <Alert variant="destructive" data-testid="organization-home-error">
          <AlertTitle>Could not load the organization</AlertTitle>
          <AlertDescription>
            <p>Check your connection and try again.</p>
            <Button type="button" variant="outline" size="sm" onClick={() => void query.refetch()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      </main>
    );
  }

  const organization = query.data;
  return (
    <main className="mx-auto grid w-full max-w-2xl gap-6 p-4 sm:p-8">
      <section aria-labelledby="org-heading" className="grid gap-2">
        <h1 id="org-heading" className="break-words text-2xl font-semibold">
          {organization.name}
        </h1>
        <dl className="grid gap-1 text-sm">
          <div className="flex gap-2">
            <dt className="font-medium">Status</dt>
            <dd>{STATUS_LABELS[organization.status]}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="font-medium">Category</dt>
            <dd>{organization.category_label}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="font-medium">Currency</dt>
            <dd>{organization.currency}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="font-medium">Slug</dt>
            <dd className="break-all">{organization.slug}</dd>
          </div>
        </dl>
        {organization.description !== "" ? (
          <p className="whitespace-pre-wrap break-words">{organization.description}</p>
        ) : null}
      </section>
      {organization.is_owner ? (
        <section aria-labelledby="settings-heading" className="grid gap-3">
          <h2 id="settings-heading" className="text-lg font-semibold">
            Settings
          </h2>
          <SettingsForm
            key={organization.updated_at}
            organizationId={organization.id}
            initial={{ name: organization.name, description: organization.description }}
          />
        </section>
      ) : null}
    </main>
  );
}
