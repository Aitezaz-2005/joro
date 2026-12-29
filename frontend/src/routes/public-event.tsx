import { CalendarX, Clock, MapPin } from "lucide-react";
import { Link, useParams } from "react-router";
import { DemoBadge } from "@/components/demo-badge";
import { PublicLayout } from "@/components/public-layout";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useEventPage, type EventPageModel } from "@/lib/data/demo-source";
import { formatDateTime } from "@/lib/events/time";

const STATUS_BADGE: Record<
  EventPageModel["status"],
  { label: string; tone: "success" | "warning" | "neutral" }
> = {
  open: { label: "Open for registration", tone: "success" },
  full: { label: "Full", tone: "warning" },
  closed: { label: "Registration closed", tone: "neutral" },
};

function EventBody({ event }: { event: EventPageModel }) {
  const badge = STATUS_BADGE[event.status];
  const slug = encodeURIComponent(event.slug);
  return (
    <article className="grid max-w-2xl gap-6">
      <header className="grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
          {event.isDemo ? <DemoBadge /> : null}
        </div>
        <h1 className="text-headline-lg break-words text-on-surface">{event.title}</h1>
        {event.organizationName ? (
          <p className="text-body-md text-on-surface-variant">
            By{" "}
            <Link className="text-primary underline" to={`/s/${slug}`}>
              {event.organizationName}
            </Link>
          </p>
        ) : (
          <p className="text-body-md">
            <Link className="text-primary underline" to={`/s/${slug}`}>
              View the organization page
            </Link>
          </p>
        )}
        <p className="flex items-start gap-2 text-body-md text-on-surface-variant">
          <Clock aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            {formatDateTime(event.startsAt)} to {formatDateTime(event.endsAt)}
          </span>
        </p>
        {event.location ? (
          <p className="flex items-start gap-2 text-body-md break-words text-on-surface-variant">
            <MapPin aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <span>{event.location}</span>
          </p>
        ) : null}
      </header>
      {event.description ? (
        <p className="text-body-lg break-words whitespace-pre-line text-on-surface">
          {event.description}
        </p>
      ) : null}
      <section
        aria-labelledby="event-register"
        className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4 shadow-card"
      >
        <h2 id="event-register" className="text-title-lg text-on-surface">
          Register
        </h2>
        <p className="text-body-md text-on-surface-variant">
          Free. Enter your name and email. You get a QR ticket and no password is needed.
        </p>
        {event.reason ? (
          <>
            <Button
              type="button"
              disabled
              aria-describedby="event-reason"
              className="min-h-11 w-full sm:w-fit"
            >
              Register
            </Button>
            <p
              id="event-reason"
              data-testid="event-reason"
              className="text-body-md text-on-surface-variant"
            >
              {event.reason}
            </p>
          </>
        ) : (
          <Button asChild className="min-h-11 w-full sm:w-fit">
            <Link to={`/s/${slug}/events/${encodeURIComponent(event.id)}/register`}>Register</Link>
          </Button>
        )}
      </section>
    </article>
  );
}

export function PublicEventRoute() {
  const { slug, eventId } = useParams();
  const query = useEventPage(slug, eventId);

  let content;
  if (!slug || !eventId || query.isPending) {
    content = <LoadingState label="Loading event..." />;
  } else if (query.isError && query.error instanceof ApiError && query.error.status === 404) {
    content = (
      <EmptyState
        testId="public-event-not-found"
        icon={CalendarX}
        title="Event not found"
        description="This event does not exist or is not public."
      />
    );
  } else if (query.isError) {
    content = (
      <ErrorState
        testId="public-event-error"
        title="Could not load this event"
        onRetry={() => void query.refetch()}
      />
    );
  } else {
    content = <EventBody event={query.data} />;
  }
  return <PublicLayout>{content}</PublicLayout>;
}
