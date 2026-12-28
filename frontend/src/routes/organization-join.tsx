import { Building2 } from "lucide-react";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { PageHeader } from "@/components/page-header";
import { MembershipStatusBadge } from "@/components/rbac/membership-status-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useApplyForMembership, useMyApplications } from "@/lib/api/members";
import { usePublicOrganizations } from "@/lib/api/public";
import { GENERIC_ERROR_MESSAGE, rbacErrorMessage } from "@/lib/rbac/schemas";

function errorText(error: unknown): string {
  return error instanceof ApiError ? rbacErrorMessage(error.code) : GENERIC_ERROR_MESSAGE;
}

function OpenOrganizations() {
  const organizations = usePublicOrganizations({ limit: 50 });
  const applications = useMyApplications();
  const apply = useApplyForMembership();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [applied, setApplied] = useState<ReadonlySet<string>>(new Set());

  if (organizations.isPending) {
    return <LoadingState label="Loading open organizations..." />;
  }
  if (organizations.isError) {
    return (
      <ErrorState
        testId="join-organizations-error"
        title="Could not load organizations"
        onRetry={() => void organizations.refetch()}
      />
    );
  }
  if (organizations.data.length === 0) {
    return (
      <EmptyState
        testId="join-organizations-empty"
        icon={Building2}
        title="No organizations are open to join right now."
        description="Check again later."
      />
    );
  }

  const pendingSlugs = new Set(
    (applications.data ?? []).filter((a) => a.status === "pending").map((a) => a.organization_slug),
  );

  function submit(slug: string) {
    setErrors((current) => ({ ...current, [slug]: "" }));
    apply.mutate(slug, {
      onSuccess: () => setApplied((current) => new Set(current).add(slug)),
      onError: (error) => setErrors((current) => ({ ...current, [slug]: errorText(error) })),
    });
  }

  return (
    <ul className="grid gap-3" aria-label="Open organizations">
      {organizations.data.map((organization) => {
        const inFlight = apply.isPending && apply.variables === organization.slug;
        const isPending = pendingSlugs.has(organization.slug) || applied.has(organization.slug);
        const error = errors[organization.slug];
        return (
          <li
            key={organization.slug}
            className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4 shadow-card"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="grid min-w-0 flex-1 gap-1">
                <span className="text-title-md break-words text-on-surface">
                  {organization.name}
                </span>
                <span className="text-body-sm text-on-surface-variant">
                  {organization.category_label}
                </span>
                {organization.description ? (
                  <p className="text-body-md break-words text-on-surface-variant">
                    {organization.description}
                  </p>
                ) : null}
              </div>
              {isPending ? (
                <MembershipStatusBadge status="pending" />
              ) : (
                <Button
                  type="button"
                  className="min-h-10 w-full sm:w-auto"
                  disabled={inFlight}
                  onClick={() => submit(organization.slug)}
                >
                  {inFlight ? "Applying..." : "Apply to join"}
                  <span className="sr-only"> {organization.name}</span>
                </Button>
              )}
            </div>
            {error ? (
              <p role="alert" className="text-body-sm text-error">
                {error}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function YourApplications() {
  const applications = useMyApplications();

  if (applications.isPending) {
    return <LoadingState label="Loading your applications..." />;
  }
  if (applications.isError) {
    return (
      <ErrorState
        testId="join-applications-error"
        title="Could not load your applications"
        onRetry={() => void applications.refetch()}
      />
    );
  }
  if (applications.data.length === 0) {
    return (
      <p data-testid="join-applications-empty" className="text-body-md text-on-surface-variant">
        You have not applied to any organization.
      </p>
    );
  }
  return (
    <ul className="grid gap-2" aria-label="Your applications">
      {applications.data.map((application) => (
        <li
          key={application.id}
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-outline-variant bg-surface p-4"
        >
          <span className="min-w-0 break-words text-body-lg text-on-surface">
            {application.organization_name}
          </span>
          <MembershipStatusBadge status={application.status} />
        </li>
      ))}
    </ul>
  );
}

export function OrganizationJoinRoute() {
  return (
    <AppShell>
      <div className="grid gap-8">
        <PageHeader
          title="Join an organization"
          description="Apply to an open organization. Its team reviews each application."
        />
        <section aria-labelledby="open-organizations-heading" className="grid gap-3">
          <h2 id="open-organizations-heading" className="text-title-lg text-on-surface">
            Open organizations
          </h2>
          <OpenOrganizations />
        </section>
        <section aria-labelledby="your-applications-heading" className="grid gap-3">
          <h2 id="your-applications-heading" className="text-title-lg text-on-surface">
            Your applications
          </h2>
          <YourApplications />
        </section>
      </div>
    </AppShell>
  );
}
