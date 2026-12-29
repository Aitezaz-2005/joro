import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { QrTicket } from "@/components/qr-ticket";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";
import { useIssueTicket, useMyRegistrations, type MyRegistration } from "@/lib/api/events";
import { REGISTRATION_STATUS_LABELS } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";

const PAGE_SIZE = 20;

function ticketErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 404) {
    return "This ticket is not available any more.";
  }
  return "Could not load your ticket. Try again.";
}

/**
 * One registration. The ticket token lives in this component's state only:
 * it is never written to storage, the query cache, or logs, and it is dropped
 * when the ticket is hidden or the row unmounts.
 */
function TicketRow({ registration }: { registration: MyRegistration }) {
  const issueTicket = useIssueTicket(registration.organization_id);
  const [token, setToken] = useState<string | null>(null);
  const status = REGISTRATION_STATUS_LABELS[registration.status];
  const isConfirmed = registration.status === "confirmed";
  const headingId = `ticket-${registration.id}`;

  function showTicket() {
    issueTicket.mutate(registration.id, {
      onSuccess: (issued) => setToken(issued.ticket_token),
    });
  }

  function hideTicket() {
    setToken(null);
    issueTicket.reset();
  }

  return (
    <li
      aria-labelledby={headingId}
      className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4"
    >
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start">
        <div className="grid min-w-0 gap-1">
          <h2 id={headingId} className="text-title-md break-words text-on-surface">
            {registration.event_title}
          </h2>
          <p className="text-body-md break-words text-on-surface-variant">
            {registration.organization_name}
            {" · "}
            <time dateTime={registration.starts_at}>{formatDateTime(registration.starts_at)}</time>
          </p>
        </div>
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
      </div>

      {isConfirmed ? (
        <div className="grid gap-3">
          {token ? (
            <div className="grid justify-items-center gap-3" data-testid="ticket-qr">
              <QrTicket
                token={token}
                size={240}
                className="max-w-full"
                title={`QR ticket for ${registration.event_title}`}
              />
              <p className="text-body-md text-center text-on-surface-variant">
                Show this code at the entrance.
              </p>
              <Button type="button" variant="outline" className="min-h-10" onClick={hideTicket}>
                Hide ticket
              </Button>
            </div>
          ) : (
            <div className="grid gap-2">
              <Button
                type="button"
                className="min-h-10 w-full sm:w-auto sm:justify-self-start"
                disabled={issueTicket.isPending}
                onClick={showTicket}
              >
                {issueTicket.isPending ? "Loading ticket…" : "Show ticket"}
              </Button>
              {issueTicket.isError ? (
                <p role="alert" className="text-body-md text-error">
                  {ticketErrorMessage(issueTicket.error)}
                </p>
              ) : null}
            </div>
          )}
        </div>
      ) : null}
    </li>
  );
}

export function MyTicketsRoute() {
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);
  const pageIndex = cursors.length - 1;
  const query = useMyRegistrations({ limit: PAGE_SIZE, cursor: cursors[pageIndex] });

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading your tickets…" />;
  } else if (query.isError) {
    body = (
      <ErrorState
        testId="my-tickets-error"
        title="Could not load your tickets"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.items.length === 0 && pageIndex === 0) {
    body = <EmptyState testId="my-tickets-empty" title="You have no event registrations yet." />;
  } else {
    const { items, next_cursor: nextCursor } = query.data;
    body = (
      <div className="grid gap-4">
        <ul aria-label="Your registrations" className="grid gap-3" data-testid="my-tickets-list">
          {items.map((registration) => (
            <TicketRow key={registration.id} registration={registration} />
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
      <PageHeader titleId="my-tickets-heading" title="My tickets" />
      {body}
    </div>
  );
}
