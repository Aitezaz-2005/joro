import { Building2, CalendarX, Clock } from "lucide-react";
import { Link, useParams } from "react-router";
import { DemoBadge } from "@/components/demo-badge";
import { EventCard } from "@/components/event-card";
import { PageHeader } from "@/components/page-header";
import { PublicLayout } from "@/components/public-layout";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { ApiError } from "@/lib/api/errors";
import { usePublicEvents } from "@/lib/api/events";
import { usePublicOrganization } from "@/lib/api/public";
import { fromPublicEvent, useOrganizationDemoEvents } from "@/lib/data/demo-source";
import { formatDateTime } from "@/lib/events/time";

function RealEvents({ slug }: { slug: string }) {
  const events = usePublicEvents(slug);
  if (events.isPending) return <LoadingState label="Loading events..." />;
  if (events.isError) {
    return (
      <ErrorState
        testId="organization-events-error"
        title="Could not load events"
        onRetry={() => void events.refetch()}
      />
    );
  }
  if (events.data.items.length === 0) {
    return (
      <EmptyState
        testId="organization-events-empty"
        title="No upcoming events"
        description="This organization has not published an event yet."
      />
    );
  }
  return (
    <ul aria-label="Events" className="grid gap-3">
      {events.data.items.map((event) => {
        const page = fromPublicEvent(slug, event);
        return (
          <li
            key={event.id}
            className="grid gap-2 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center"
          >
            <div className="grid min-w-0 gap-1">
              <h3 className="text-title-md break-words text-on-surface">
                <Link
                  className="hover:underline"
                  to={`/s/${encodeURIComponent(slug)}/events/${encodeURIComponent(event.id)}`}
                >
                  {event.title}
                </Link>
              </h3>
              <p className="flex items-center gap-2 text-body-md text-on-surface-variant">
                <Clock aria-hidden="true" className="size-4 shrink-0" />
                {formatDateTime(event.starts_at)}
              </p>
            </div>
            <StatusBadge tone={page.status === "open" ? "success" : "neutral"}>
              {page.status === "open" ? "Open" : page.status === "full" ? "Full" : "Closed"}
            </StatusBadge>
          </li>
        );
      })}
    </ul>
  );
}

function DemoEvents({ slug }: { slug: string }) {
  const demo = useOrganizationDemoEvents(slug, true);
  if (!demo.data || demo.data.length === 0) return null;
  return (
    <ul aria-label="Events" className="grid gap-4 sm:grid-cols-2">
      {demo.data.map((event) => (
        <EventCard key={event.id} event={event} heading="h3" />
      ))}
    </ul>
  );
}

export function OrganizationPageRoute() {
  const { slug } = useParams<{ slug: string }>();
  const organization = usePublicOrganization(slug);
  const demo = useOrganizationDemoEvents(slug, organization.isError);
  const demoOrganization = demo.data && demo.data.length > 0 ? demo.data[0] : null;

  let body;
  if (organization.isPending || (organization.isError && demo.isPending)) {
    body = <LoadingState label="Loading organization..." />;
  } else if (
    !slug ||
    (organization.isError && !demoOrganization && isNotFound(organization.error))
  ) {
    body = (
      <EmptyState
        testId="organization-not-found"
        icon={CalendarX}
        title="Organization not found"
        description="This organization does not exist or is not public."
      />
    );
  } else if (organization.isError && !demoOrganization) {
    body = (
      <ErrorState
        testId="organization-error"
        title="Could not load this organization"
        onRetry={() => void organization.refetch()}
      />
    );
  } else {
    const name = organization.data?.name ?? demoOrganization?.organizationName ?? "";
    body = (
      <div className="grid gap-8">
        <PageHeader
          titleId="organization-heading"
          title={name}
          eyebrow={
            <>
              <Building2 aria-hidden="true" className="size-4 text-on-surface-variant" />
              <span className="text-label-md text-on-surface-variant">
                {organization.data?.category_label ?? demoOrganization?.category}
              </span>
              {organization.data ? null : <DemoBadge />}
            </>
          }
          description={organization.data?.description || undefined}
        />
        <section aria-labelledby="organization-events" className="grid gap-3">
          <h2 id="organization-events" className="text-title-lg text-on-surface">
            Events
          </h2>
          {organization.data ? (
            <RealEvents slug={slug as string} />
          ) : (
            <DemoEvents slug={slug as string} />
          )}
        </section>
      </div>
    );
  }

  return <PublicLayout>{body}</PublicLayout>;
}

function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}
