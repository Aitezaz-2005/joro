import { zodResolver } from "@hookform/resolvers/zod";
import { useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { CalendarDays, Plus, Ticket, UserCheck, Users, type LucideIcon } from "lucide-react";
import { Link, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { DemoBadge } from "@/components/demo-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { OrganizationStatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
import { useDashboardNumbers, isDemoUnavailable } from "@/lib/data/demo-source";
import { eventNewPath } from "@/lib/org/paths";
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
            className={
              message.kind === "error" ? "text-body-md text-error" : "text-body-md text-success"
            }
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

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-b border-outline-variant py-3 last:border-b-0 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4">
      <dt className="text-label-lg text-on-surface-variant">{label}</dt>
      <dd className="min-w-0 break-words text-body-md text-on-surface">{children}</dd>
    </div>
  );
}

const NUMBER_ICONS: Record<string, LucideIcon> = {
  events: CalendarDays,
  registrations: Ticket,
  checkedIn: UserCheck,
  team: Users,
};

function NumberIcon({ name }: { name: string }) {
  const Icon = NUMBER_ICONS[name] ?? CalendarDays;
  return (
    <span
      aria-hidden="true"
      className="hidden size-10 shrink-0 items-center justify-center rounded-md bg-primary-container text-on-primary-container min-[400px]:inline-flex"
    >
      <Icon className="size-5" />
    </span>
  );
}

/** At most four numbers. No finance or announcement tiles. */
function OverviewNumbers() {
  const numbers = useDashboardNumbers();
  let body;
  if (numbers.isPending) {
    body = <LoadingState label="Loading numbers..." />;
  } else if (numbers.isError && isDemoUnavailable(numbers.error)) {
    body = (
      <EmptyState
        testId="overview-unavailable"
        title="Numbers are not available yet"
        description="Event numbers appear here in a later update."
      />
    );
  } else if (numbers.isError) {
    body = (
      <ErrorState
        testId="overview-error"
        title="Could not load the numbers"
        onRetry={() => void numbers.refetch()}
      />
    );
  } else {
    body = (
      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="overview-numbers">
        {numbers.data.slice(0, 4).map((item) => (
          <li
            key={item.key}
            className="flex min-w-0 items-start gap-3 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:p-5"
          >
            <NumberIcon name={item.key} />
            <div className="grid min-w-0 gap-1">
              <p className="text-label-md break-words text-on-surface-variant">{item.label}</p>
              <p className="font-display text-headline-lg text-on-surface">{item.value}</p>
            </div>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="overview-heading" className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="overview-heading" className="text-title-lg text-on-surface">
          Overview
        </h2>
        {numbers.isSuccess ? <DemoBadge /> : null}
      </div>
      {body}
    </section>
  );
}
export function OrganizationHomeRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const query = useOrganization(organizationId);

  if (query.isPending) {
    return <LoadingState label="Loading..." />;
  }
  if (query.isError || !organizationId) {
    return (
      <ErrorState
        testId="organization-home-error"
        title="Could not load the organization"
        onRetry={() => void query.refetch()}
      />
    );
  }

  const organization = query.data;
  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="org-heading"
        title={organization.name}
        actions={
          <Button asChild className="min-h-10 w-full sm:w-auto">
            <Link to={eventNewPath(organization.id)}>
              <Plus aria-hidden="true" />
              Create event
            </Link>
          </Button>
        }
        eyebrow={
          <>
            <OrganizationStatusBadge status={organization.status} />
            {organization.is_owner ? (
              <span className="text-label-md text-on-surface-variant">Organization Owner</span>
            ) : null}
          </>
        }
        description={
          organization.description !== "" ? (
            <span className="whitespace-pre-wrap">{organization.description}</span>
          ) : undefined
        }
      />

      <OverviewNumbers />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <Card>
          <CardHeader>
            <CardTitle id="details-heading">Details</CardTitle>
            <CardDescription>
              The slug and currency are fixed when the application is made.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <dl>
              <Detail label="Category">{organization.category_label}</Detail>
              <Detail label="Currency">
                <span className="font-mono text-mono-md">{organization.currency}</span>
              </Detail>
              <Detail label="Slug">
                <span className="font-mono text-mono-md break-all">{organization.slug}</span>
              </Detail>
            </dl>
          </CardContent>
        </Card>

        {organization.is_owner ? (
          <Card>
            <CardHeader>
              <CardTitle id="settings-heading">Settings</CardTitle>
              <CardDescription>Only the Organization Owner can change these.</CardDescription>
            </CardHeader>
            <CardContent>
              <SettingsForm
                key={organization.updated_at}
                organizationId={organization.id}
                initial={{ name: organization.name, description: organization.description }}
              />
            </CardContent>
          </Card>
        ) : null}
      </div>
    </div>
  );
}
