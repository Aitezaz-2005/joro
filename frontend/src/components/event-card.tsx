import { ArrowRight } from "lucide-react";
import { Link } from "react-router";
import { StatusBadge } from "@/components/status-badge";
import type { ExploreEvent } from "@/lib/events/explore-filter";
import { formatDateTime } from "@/lib/events/time";

const STATUS: Record<
  ExploreEvent["status"],
  { label: string; tone: "success" | "warning" | "neutral" }
> = {
  open: { label: "Open", tone: "success" },
  full: { label: "Full", tone: "warning" },
  closed: { label: "Closed", tone: "neutral" },
};

/** One event in a list, in the card style of the discover design. */
export function EventCard({
  event,
  heading: Heading = "h2",
}: {
  event: ExploreEvent;
  heading?: "h2" | "h3";
}) {
  const status = STATUS[event.status];
  const href = `/s/${encodeURIComponent(event.slug)}/events/${encodeURIComponent(event.id)}`;
  return (
    <li className="grid content-start gap-2 rounded-lg border border-outline-variant bg-surface p-4 shadow-card">
      <p className="text-label-md tracking-wide text-primary uppercase">
        <time dateTime={event.startsAt}>{formatDateTime(event.startsAt)}</time>
      </p>
      <Heading className="text-title-lg break-words text-on-surface">{event.title}</Heading>
      <p className="text-body-md break-words text-on-surface-variant">
        {event.city ? `${event.category} · ${event.city}` : event.category}
      </p>
      <p className="text-body-md break-words text-on-surface-variant">
        {event.location ? `${event.organizationName} · ${event.location}` : event.organizationName}
      </p>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 border-t border-outline-variant pt-3">
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        <Link
          to={href}
          aria-label={`View ${event.title}`}
          className="inline-flex min-h-10 items-center gap-1 rounded-sm text-label-lg text-primary outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/40"
        >
          View
          <ArrowRight aria-hidden="true" className="size-4" />
        </Link>
      </div>
    </li>
  );
}
