import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";

import { AppHeader } from "@/components/app-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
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
import { orgPath } from "@/lib/org/paths";
import { useCategories, useCreateOrganization, type Organization } from "@/lib/api/organizations";
import {
  DESCRIPTION_MAX,
  NAME_MAX,
  organizationApplicationSchema,
  type OrganizationApplication,
  type OrganizationApplicationInput,
} from "@/lib/org/schemas";

const GENERIC_ERROR = "Something went wrong. Try again.";
const DEFAULT_CURRENCY = "PKR";

function PendingConfirmation({ organization }: { organization: Organization }) {
  return (
    <div className="grid gap-4" data-testid="application-submitted">
      <Alert role="status">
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

export function OrganizationNewRoute() {
  const categories = useCategories();
  const create = useCreateOrganization();
  const [formError, setFormError] = useState<string | null>(null);
  const [limitReached, setLimitReached] = useState(false);
  const [submitted, setSubmitted] = useState<Organization | null>(null);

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

  async function onSubmit(values: OrganizationApplication) {
    setFormError(null);
    setLimitReached(false);
    try {
      setSubmitted(await create.mutateAsync(values));
    } catch (error) {
      if (error instanceof ApiError && error.code === "slug_taken") {
        form.setError("slug", { message: error.message });
        form.setFocus("slug");
      } else if (error instanceof ApiError && error.code === "pending_limit_reached") {
        setLimitReached(true);
      } else if (error instanceof ApiError && error.status === 422) {
        const fields = ["name", "slug", "category_id", "description", "currency"] as const;
        let matched = false;
        for (const detail of error.details ?? []) {
          const field = fields.find((f) => detail.loc.includes(f));
          if (field) {
            form.setError(field, { message: detail.msg });
            matched = true;
          }
        }
        if (!matched) setFormError("Check the entered values and try again.");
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
    body = (
      <p role="status" aria-live="polite">
        Loading...
      </p>
    );
  } else if (categories.isError) {
    const denied = categories.error instanceof ApiError && categories.error.status === 403;
    body = denied ? (
      <Alert variant="destructive" data-testid="application-permission-denied">
        <AlertTitle>Access denied</AlertTitle>
        <AlertDescription>
          You do not have permission to apply for an organization.
        </AlertDescription>
      </Alert>
    ) : (
      <Alert variant="destructive" data-testid="application-error">
        <AlertTitle>Could not load the form</AlertTitle>
        <AlertDescription>
          <p>Check your connection and try again.</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void categories.refetch()}
          >
            Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else {
    body = (
      <Form {...form}>
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
          {limitReached ? (
            <Alert variant="destructive" role="alert" data-testid="pending-limit-alert">
              <AlertTitle>Too many pending applications</AlertTitle>
              <AlertDescription>
                You already have 3 applications waiting for review. Wait for a decision before
                applying again.
              </AlertDescription>
            </Alert>
          ) : null}
          <FormField
            control={form.control}
            name="name"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Name</FormLabel>
                <FormControl>
                  <Input {...field} type="text" maxLength={NAME_MAX} autoComplete="organization" />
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
                  Used in the public address. Lowercase letters, digits, and hyphens. It cannot be
                  changed later.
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
          {formError ? (
            <p role="alert" className="text-sm text-destructive">
              {formError}
            </p>
          ) : null}
          <Button type="submit" disabled={create.isPending} className="w-full sm:w-auto">
            {create.isPending ? "Submitting..." : "Submit application"}
          </Button>
        </form>
      </Form>
    );
  }

  return (
    <>
      <AppHeader />
      <main className="mx-auto w-full max-w-xl p-4 sm:p-8">
        <h1 className="mb-4 text-2xl font-semibold">Apply for an organization</h1>
        {body}
      </main>
    </>
  );
}
