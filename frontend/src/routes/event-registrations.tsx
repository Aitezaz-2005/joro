import { useState } from "react";
import { Link, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { FilterChips, type FilterChipOption } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiFetchText } from "@/lib/api/client";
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

/** Owner and Manager (registrations.view). The server checks again and audits the export. */
function ExportButton({ organizationId, eventId }: { organizationId: string; eventId: string }) {
  const [state, setState] = useState<"idle" | "pending" | "error" | "denied">("idle");
  async function download() {
    setState("pending");
    try {
      const csv = await apiFetchText(
        `${orgPath(organizationId, "events")}/${encodeURIComponent(eventId)}/registrations/export`,
      );
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `registrations-${eventId}.csv`;
      link.click();
      URL.revokeObjectURL(url);
      setState("idle");
    } catch (error) {
      setState(isForbidden(error) ? "denied" : "error");
    }
  }
  return (
    <div className="grid gap-1">
      <Button
        type="button"
        variant="outline"
        className="min-h-10"
        disabled={state === "pending"}
        onClick={() => void download()}
      >
        {state === "pending" ? "Preparing CSV..." : "Export CSV"}
      </Button>
      {state === "error" || state === "denied" ? (
        <p role="alert" className="text-body-md text-error">
          {state === "denied"
            ? "You do not have permission to export registrations."
            : "Could not export. Try again."}
        </p>
      ) : null}
    </div>
  );
}

export function EventRegistrationsRoute() {
  const { organizationId, eventId } = useParams<{
    organizationId: string;
    eventId: string;
  }>();
  const [status, setStatus] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  // Cursor history: index 0 is the first page (no cursor).
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);
  const pageIndex = cursors.length - 1;
  const cursor = cursors[pageIndex];

  const query = useEventRegistrations(organizationId, eventId, {
    limit: PAGE_SIZE,
    cursor,
    status: status === "all" ? undefined : status,
    q: q || undefined,
  });

  function changeStatus(value: StatusFilter) {
    setStatus(value);
    setCursors([undefined]);
  }

  function submitSearch(value: string) {
    setQ(value.trim());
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
          status === "all" && !q
            ? "No one has registered yet."
            : "No registrations match this filter."
        }
        action={
          status === "all" && !q ? undefined : (
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              onClick={() => {
                setSearch("");
                setQ("");
                changeStatus("all");
              }}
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
            <div className="flex flex-wrap items-start gap-2">
              <ExportButton organizationId={organizationId} eventId={eventId} />
              <Button asChild variant="outline" className="min-h-10">
                <Link to={`${orgPath(organizationId, "events")}/${encodeURIComponent(eventId)}`}>
                  Back to event
                </Link>
              </Button>
            </div>
          ) : undefined
        }
      />
      <form
        role="search"
        aria-label="Search participants"
        className="flex flex-col gap-2 sm:flex-row sm:items-end"
        onSubmit={(event) => {
          event.preventDefault();
          submitSearch(search);
        }}
      >
        <div className="grid flex-1 gap-1.5">
          <Label htmlFor="participant-search">Search by name</Label>
          <Input
            id="participant-search"
            type="search"
            value={search}
            maxLength={100}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" className="min-h-11">
          Search
        </Button>
      </form>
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
