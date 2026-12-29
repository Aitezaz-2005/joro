import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";

import { AppShell } from "@/components/app-shell";
import { PageHeader } from "@/components/page-header";
import { ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { RateLimitedError } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useMe } from "@/lib/api/me";
import { orgPath } from "@/lib/org/paths";
import { useCategories, useCreateOrganization, type Organization } from "@/lib/api/organizations";
import {
  DESCRIPTION_MAX,
  NAME_MAX,
  organizationApplicationSchema,
  type OrganizationApplication,
  type OrganizationApplicationInput,
} from "@/lib/org/schemas";
import { cn } from "@/lib/utils";

const GENERIC_ERROR = "Something went wrong. Try again.";
const DEFAULT_CURRENCY = "PKR";

const STEPS = ["Account", "Organization details", "Review"] as const;
const DETAIL_FIELDS = ["name", "slug", "category_id", "description", "currency"] as const;

function PendingConfirmation({ organization }: { organization: Organization }) {
  return (
    <div className="grid gap-4" data-testid="application-submitted">
      <Alert role="status" variant="success">
        <AlertTitle>Application pending review</AlertTitle>
        <AlertDescription>
          Your application for {organization.name} was submitted. A Platform Administrator will
          review it. You can see its status in your organizations.
        </AlertDescription>
      </Alert>
      <div className="flex flex-wrap gap-2">
        <Button asChild className="w-full sm:w-auto">
          <Link to={orgPath(organization.id)}>View application</Link>
        </Button>
        <Button asChild variant="outline" className="w-full sm:w-auto">
          <Link to="/organizations">Back to organizations</Link>
        </Button>
      </div>
    </div>
  );
}

function Progress({ step }: { step: number }) {
  return (
    <div className="grid gap-2">
      <p className="text-label-md text-on-surface-variant" data-testid="step-count">
        Step {step + 1} of {STEPS.length}
      </p>
      <ol aria-label="Progress" className="grid grid-cols-3 gap-2">
        {STEPS.map((label, index) => (
          <li
            key={label}
            aria-current={index === step ? "step" : undefined}
            className={cn(
              "grid gap-1 border-t-4 pt-2 text-label-md",
              index <= step
                ? "border-primary text-on-surface"
                : "border-outline-variant text-on-surface-variant",
            )}
          >
            <span className="break-words">{label}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function AccountStep() {
  const me = useMe();
  if (me.isPending) return <LoadingState label="Loading your account..." />;
  if (me.isError) {
    return (
      <ErrorState
        testId="account-error"
        title="Could not load your account"
        onRetry={() => void me.refetch()}
      />
    );
  }
  return (
    <dl className="grid gap-2" data-testid="account-step">
      <div className="grid gap-1">
        <dt className="text-label-lg text-on-surface-variant">Signed in as</dt>
        <dd className="text-body-md break-words text-on-surface">{me.data.display_name}</dd>
      </div>
      <div className="grid gap-1">
        <dt className="text-label-lg text-on-surface-variant">Email</dt>
        <dd className="text-body-md break-words text-on-surface">{me.data.email}</dd>
      </div>
    </dl>
  );
}

export function OrganizationNewRoute() {
  const categories = useCategories();
  const create = useCreateOrganization();
  const [formError, setFormError] = useState<string | null>(null);
  const [limitReached, setLimitReached] = useState(false);
  const [submitted, setSubmitted] = useState<Organization | null>(null);
  const [step, setStep] = useState(0);

  const form = useForm<OrganizationApplicationInput, unknown, OrganizationApplication>({
    resolver: zodResolver(organizationApplicationSchema),
    defaultValues: {
      name: "",
      slug: "",
      category_id: "",
      description: "",
      currency: DEFAULT_CURRENCY,
    },
  });

  async function nextFromDetails() {
    const valid = await form.trigger([...DETAIL_FIELDS]);
    if (valid) setStep(2);
  }

  async function onSubmit(values: OrganizationApplication) {
    setFormError(null);
    setLimitReached(false);
    try {
      setSubmitted(await create.mutateAsync(values));
    } catch (error) {
      if (error instanceof ApiError && error.code === "slug_taken") {
        form.setError("slug", { message: error.message });
        setStep(1);
        // Focus the field once the details step is shown again.
        setTimeout(() => form.setFocus("slug"), 0);
      } else if (error instanceof ApiError && error.code === "pending_limit_reached") {
        setLimitReached(true);
      } else if (error instanceof ApiError && error.status === 422) {
        let matched = false;
        for (const detail of error.details ?? []) {
          const field = DETAIL_FIELDS.find((f) => detail.loc.includes(f));
          if (field) {
            form.setError(field, { message: detail.msg });
            matched = true;
          }
        }
        if (matched) setStep(1);
        else setFormError("Check the entered values and try again.");
      } else if (error instanceof RateLimitedError) {
        setFormError("Too many requests. Try again shortly.");
      } else {
        setFormError(GENERIC_ERROR);
      }
    }
  }

  let body;
  if (submitted) {
    body = <PendingConfirmation organization={submitted} />;
  } else if (categories.isPending) {
    body = <LoadingState label="Loading..." />;
  } else if (categories.isError) {
    const denied = categories.error instanceof ApiError && categories.error.status === 403;
    body = denied ? (
      <PermissionDeniedState
        testId="application-permission-denied"
        description="You do not have permission to apply for an organization."
      />
    ) : (
      <ErrorState
        testId="application-error"
        title="Could not load the form"
        onRetry={() => void categories.refetch()}
      />
    );
  } else {
    const values = form.getValues();
    const categoryLabel =
      categories.data.find((category) => category.id === values.category_id)?.label ?? "";
    body = (
      <div className="grid gap-6">
        <Progress step={step} />
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
            {step === 0 ? (
              <>
                <AccountStep />
                <div className="flex justify-end">
                  <Button type="button" className="w-full sm:w-auto" onClick={() => setStep(1)}>
                    Next
                  </Button>
                </div>
              </>
            ) : null}
            {step === 1 ? (
              <>
                <FormField
                  control={form.control}
                  name="name"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Name</FormLabel>
                      <FormControl>
                        <Input
                          {...field}
                          type="text"
                          maxLength={NAME_MAX}
                          autoComplete="organization"
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={form.control}
                  name="slug"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Slug</FormLabel>
                      <FormControl>
                        <Input
                          {...field}
                          type="text"
                          autoCapitalize="none"
                          autoCorrect="off"
                          spellCheck={false}
                        />
                      </FormControl>
                      <FormDescription>
                        Used in the public address. Lowercase letters, digits, and hyphens. It
                        cannot be changed later.
                      </FormDescription>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={form.control}
                  name="category_id"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Category</FormLabel>
                      <Select value={field.value} onValueChange={field.onChange}>
                        <FormControl>
                          <SelectTrigger ref={field.ref} onBlur={field.onBlur} className="w-full">
                            <SelectValue placeholder="Choose a category" />
                          </SelectTrigger>
                        </FormControl>
                        <SelectContent>
                          {categories.data.map((category) => (
                            <SelectItem key={category.id} value={category.id}>
                              {category.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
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
                <FormField
                  control={form.control}
                  name="currency"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Currency</FormLabel>
                      <FormControl>
                        <Input {...field} type="text" maxLength={3} autoCapitalize="characters" />
                      </FormControl>
                      <FormDescription>Three-letter code, for example PKR.</FormDescription>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-between">
                  <Button
                    type="button"
                    variant="outline"
                    className="w-full sm:w-auto"
                    onClick={() => setStep(0)}
                  >
                    Back
                  </Button>
                  <Button
                    type="button"
                    className="w-full sm:w-auto"
                    onClick={() => void nextFromDetails()}
                  >
                    Review application
                  </Button>
                </div>
              </>
            ) : null}
            {step === 2 ? (
              <>
                {limitReached ? (
                  <Alert variant="destructive" role="alert" data-testid="pending-limit-alert">
                    <AlertTitle>Too many pending applications</AlertTitle>
                    <AlertDescription>
                      You already have 3 applications waiting for review. Wait for a decision before
                      applying again.
                    </AlertDescription>
                  </Alert>
                ) : null}
                <dl className="grid gap-3" data-testid="review-step">
                  {[
                    ["Organization", values.name],
                    ["Address", values.slug],
                    ["Category", categoryLabel],
                    ["Description", values.description],
                    ["Currency", values.currency],
                  ].map(([label, value]) => (
                    <div key={label} className="grid gap-1">
                      <dt className="text-label-lg text-on-surface-variant">{label}</dt>
                      <dd className="text-body-md break-words whitespace-pre-line text-on-surface">
                        {value || "Not set"}
                      </dd>
                    </div>
                  ))}
                </dl>
                {formError ? (
                  <p role="alert" className="text-sm text-destructive">
                    {formError}
                  </p>
                ) : null}
                <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-between">
                  <Button
                    type="button"
                    variant="outline"
                    className="w-full sm:w-auto"
                    onClick={() => setStep(1)}
                  >
                    Edit details
                  </Button>
                  <Button type="submit" disabled={create.isPending} className="w-full sm:w-auto">
                    {create.isPending ? "Submitting..." : "Submit application"}
                  </Button>
                </div>
              </>
            ) : null}
          </form>
        </Form>
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto grid w-full max-w-2xl gap-6">
        <PageHeader
          title="Apply for an organization"
          description="Tell us about your organization. A Platform Administrator reviews every application before the workspace opens."
        />
        <Card>
          <CardContent>{body}</CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
