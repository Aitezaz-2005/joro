import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { FilterChips, type FilterChipOption } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useEvents, type EventModel, type EventStatus } from "@/lib/api/events";
import { useMyAccess } from "@/lib/api/permissions";
import { eventDisplayState } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";
import { orgPath } from "@/lib/org/paths";

const PAGE_SIZE = 20;

type StatusFilter = "all" | EventStatus;

const STATUS_OPTIONS: readonly FilterChipOption<StatusFilter>[] = [
  { value: "all", label: "All" },
  { value: "draft", label: "Draft" },
  { value: "published", label: "Published" },
  { value: "completed", label: "Completed" },
  { value: "cancelled", label: "Cancelled" },
  { value: "archived", label: "Archived" },
];

const FORMAT_LABELS: Record<EventModel["format"], string> = {
  physical: "In person",
  online: "Online",
  hybrid: "Hybrid",
};

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

function EventRow({ organizationId, event }: { organizationId: string; event: EventModel }) {
  const state = eventDisplayState(event);
  return (
    <li className="rounded-lg border border-outline-variant bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid min-w-0 gap-1">
          <Link
            to={orgPath(organizationId, `events/${encodeURIComponent(event.id)}`)}
            className="text-title-md break-words text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:outline-none"
          >
            {event.title}
          </Link>
          <p className="text-body-md text-on-surface-variant">
            <time dateTime={event.starts_at}>{formatDateTime(event.starts_at)}</time>
            {" · "}
            {FORMAT_LABELS[event.format]}
            {event.cost_designation === "paid" ? " · Paid" : " · Free"}
          </p>
        </div>
        <StatusBadge tone={state.tone}>{state.label}</StatusBadge>
      </div>
    </li>
  );
}

function EventList({ organizationId, canManage }: { organizationId: string; canManage: boolean }) {
  const [status, setStatus] = useState<StatusFilter>("all");
  // Cursor stack: the last entry is the cursor of the visible page.
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);
  const cursor = cursors[cursors.length - 1];

  const query = useEvents(organizationId, {
    status: status === "all" ? undefined : status,
    limit: PAGE_SIZE,
    cursor,
  });

  function changeStatus(next: StatusFilter) {
    setStatus(next);
    setCursors([undefined]);
  }

  const createAction = canManage ? (
    <Button asChild className="min-h-10">
      <Link to={orgPath(organizationId, "events/new")}>Create event</Link>
    </Button>
  ) : undefined;

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading events…" />;
  } else if (query.isError) {
    body = isForbidden(query.error) ? (
      <PermissionDeniedState testId="events-denied" />
    ) : (
      <ErrorState
        testId="events-error"
        title="Could not load events"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.items.length === 0) {
    body = (
      <EmptyState
        testId="events-empty"
        icon={CalendarDays}
        title={status === "all" ? "No events yet." : "No events match this filter."}
        description={
          status === "all" && canManage
            ? "Create the first event for your organization."
            : undefined
        }
        action={
          status !== "all" ? (
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              onClick={() => changeStatus("all")}
            >
              Clear filter
            </Button>
          ) : (
            createAction
          )
        }
      />
    );
  } else {
    const { items, next_cursor: nextCursor } = query.data;
    body = (
      <>
        <ul aria-label="Events" className="grid gap-2" data-testid="events-list">
          {items.map((event) => (
            <EventRow key={event.id} organizationId={organizationId} event={event} />
          ))}
        </ul>
        {cursors.length > 1 || nextCursor ? (
          <nav aria-label="Pagination" className="flex flex-wrap items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              className="min-h-10 min-w-10"
              disabled={cursors.length <= 1}
              onClick={() => setCursors((stack) => stack.slice(0, -1))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              className="min-h-10 min-w-10"
              disabled={!nextCursor}
              onClick={() => nextCursor && setCursors((stack) => [...stack, nextCursor])}
            >
              Next
            </Button>
          </nav>
        ) : null}
      </>
    );
  }

  return (
    <div className="grid gap-4">
      <FilterChips
        label="Filter by status"
        options={STATUS_OPTIONS}
        value={status}
        onChange={changeStatus}
      />
      {body}
    </div>
  );
}

export function EventsRoute() {
  const { organizationId } = useParams<{ organizationId: string }>();
  const access = useMyAccess(organizationId);

  const canManage = access.data?.permissions.includes("events.manage") ?? false;

  let content;
  if (!organizationId || access.isPending) {
    content = <LoadingState label="Loading events…" />;
  } else if (access.isError) {
    content = isForbidden(access.error) ? (
      <PermissionDeniedState testId="events-denied" />
    ) : (
      <ErrorState
        testId="events-error"
        title="Could not check your access"
        onRetry={() => void access.refetch()}
      />
    );
  } else {
    content = <EventList organizationId={organizationId} canManage={canManage} />;
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="events-heading"
        title="Events"
        actions={
          organizationId && canManage ? (
            <Button asChild className="min-h-10">
              <Link to={orgPath(organizationId, "events/new")}>Create event</Link>
            </Button>
          ) : undefined
        }
      />
      {content}
    </div>
  );
}
