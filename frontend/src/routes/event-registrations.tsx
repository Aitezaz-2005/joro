import { useState } from "react";
import { Link, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { FilterChips, type FilterChipOption } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useEventRegistrations, type Participant, type RegistrationStatus } from "@/lib/api/events";
import { REGISTRATION_STATUS_LABELS } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";
import { orgPath } from "@/lib/org/paths";

const PAGE_SIZE = 20;

type StatusFilter = "all" | RegistrationStatus;

const STATUS_OPTIONS: readonly FilterChipOption<StatusFilter>[] = [
  { value: "all", label: "All" },
  { value: "confirmed", label: "Confirmed" },
  { value: "pending_payment", label: "Pending payment" },
  { value: "cancelled", label: "Cancelled" },
  { value: "rejected", label: "Rejected" },
];

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

function ParticipantRow({ participant }: { participant: Participant }) {
  const status = REGISTRATION_STATUS_LABELS[participant.status];
  return (
    <li className="grid gap-2 rounded-lg border border-outline-variant bg-surface p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
      <div className="grid min-w-0 gap-1">
        <p className="text-title-md break-words text-on-surface">{participant.display_name}</p>
        <p className="text-body-md break-words text-on-surface-variant">
          {participant.ticket_type_name}
          {" · "}
          <time dateTime={participant.registered_at}>
            {formatDateTime(participant.registered_at)}
          </time>
        </p>
      </div>
      <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
    </li>
  );
}

export function EventRegistrationsRoute() {
  const { organizationId, eventId } = useParams<{
    organizationId: string;
    eventId: string;
  }>();
  const [status, setStatus] = useState<StatusFilter>("all");
  // Cursor history: index 0 is the first page (no cursor).
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);
  const pageIndex = cursors.length - 1;
  const cursor = cursors[pageIndex];

  const query = useEventRegistrations(organizationId, eventId, {
    limit: PAGE_SIZE,
    cursor,
    status: status === "all" ? undefined : status,
  });

  function changeStatus(value: StatusFilter) {
    setStatus(value);
    setCursors([undefined]);
  }

  let body;
  if (!organizationId || !eventId || query.isPending) {
    body = <LoadingState label="Loading participants…" />;
  } else if (query.isError) {
    body = isForbidden(query.error) ? (
      <PermissionDeniedState
        testId="registrations-denied"
        description="You do not have permission to view the participants of this event."
      />
    ) : (
      <ErrorState
        testId="registrations-error"
        title="Could not load participants"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.items.length === 0 && pageIndex === 0) {
    body = (
      <EmptyState
        testId="registrations-empty"
        title={
          status === "all" ? "No one has registered yet." : "No registrations match this filter."
        }
        action={
          status === "all" ? undefined : (
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              onClick={() => changeStatus("all")}
            >
              Clear filter
            </Button>
          )
        }
      />
    );
  } else {
    const { items, next_cursor: nextCursor } = query.data;
    body = (
      <div className="grid gap-4">
        <ul aria-label="Participants" className="grid gap-2" data-testid="participant-list">
          {items.map((participant) => (
            <ParticipantRow key={participant.registration_id} participant={participant} />
          ))}
        </ul>
        {pageIndex > 0 || nextCursor ? (
          <nav
            aria-label="Pagination"
            className="flex flex-wrap items-center justify-between gap-3"
          >
            <p className="text-body-md text-on-surface-variant">Page {pageIndex + 1}</p>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                className="min-h-10 min-w-10"
                disabled={pageIndex === 0}
                onClick={() => setCursors((prev) => prev.slice(0, -1))}
              >
                Previous
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-10 min-w-10"
                disabled={!nextCursor}
                onClick={() => {
                  if (nextCursor) setCursors((prev) => [...prev, nextCursor]);
                }}
              >
                Next
              </Button>
            </div>
          </nav>
        ) : null}
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="event-registrations-heading"
        title="Participants"
        actions={
          organizationId && eventId ? (
            <Button asChild variant="outline" className="min-h-10">
              <Link to={`${orgPath(organizationId, "events")}/${encodeURIComponent(eventId)}`}>
                Back to event
              </Link>
            </Button>
          ) : undefined
        }
      />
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
