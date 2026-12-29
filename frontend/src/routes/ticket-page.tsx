import { useQuery } from "@tanstack/react-query";
import { Ticket as TicketIcon, TicketX } from "lucide-react";
import { Link, useLocation, useParams } from "react-router";
import { DemoBadge } from "@/components/demo-badge";
import { PublicLayout } from "@/components/public-layout";
import { QrTicket } from "@/components/qr-ticket";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { findTicketByToken } from "@/lib/data/demo-source";
import { StatusBadge } from "@/components/status-badge";
import { TICKET_STORAGE_FAILED_MESSAGE } from "@/lib/tickets/device-tickets";

function formatDate(iso: string): string {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(iso));
}

function formatTime(iso: string): string {
  return new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(
    new Date(iso),
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const picked = parts.length > 1 ? [parts[0], parts[parts.length - 1]] : parts;
  return (
    picked
      .map((part) => Array.from(part ?? "")[0] ?? "")
      .join("")
      .toUpperCase() || "?"
  );
}

export function TicketPageRoute() {
  const { token } = useParams<{ token: string }>();
  const location = useLocation();
  const storageFailed =
    (location.state as { storageFailed?: boolean } | null)?.storageFailed === true;
  const query = useQuery({
    queryKey: ["ticket", token ?? ""],
    enabled: Boolean(token),
    retry: false,
    queryFn: () => findTicketByToken(token as string),
  });

  let body;
  if (!token || query.isPending) {
    body = <LoadingState label="Loading your ticket..." />;
  } else if (query.isError) {
    body = (
      <ErrorState
        testId="ticket-error"
        title="Could not load this ticket"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data === null) {
    body = (
      <EmptyState
        testId="ticket-not-found"
        icon={TicketX}
        title="Ticket not found"
        description="This ticket link is not valid on this device."
        action={
          <Button asChild variant="outline" className="min-h-10">
            <Link to="/my-tickets">My tickets</Link>
          </Button>
        }
      />
    );
  } else {
    const { ticket, isDemo } = query.data;
    body = (
      <div className="grid gap-4">
        <article
          aria-labelledby="ticket-heading"
          className="overflow-hidden rounded-lg border border-outline-variant bg-surface shadow-card"
        >
          <header className="grid gap-3 bg-inverse-surface px-5 py-5 text-inverse-on-surface">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-sm bg-white/10 px-2 py-0.5 font-mono text-mono-md tracking-wide uppercase">
                <TicketIcon aria-hidden="true" className="size-4" />
                Admit one
              </span>
              <div className="flex flex-wrap gap-2">
                {isDemo ? <DemoBadge /> : null}
                <StatusBadge tone="success">Confirmed</StatusBadge>
              </div>
            </div>
            <h1
              id="ticket-heading"
              className="text-headline-md break-words text-inverse-on-surface"
            >
              {ticket.eventTitle}
            </h1>
          </header>
          <div className="grid gap-4 px-5 py-5">
            <dl className="grid grid-cols-2 gap-4">
              <div className="grid gap-1">
                <dt className="font-mono text-mono-md tracking-wide text-on-surface-variant uppercase">
                  Date
                </dt>
                <dd className="text-title-md text-on-surface">
                  <time dateTime={ticket.startsAt}>{formatDate(ticket.startsAt)}</time>
                </dd>
              </div>
              <div className="grid gap-1">
                <dt className="font-mono text-mono-md tracking-wide text-on-surface-variant uppercase">
                  Time
                </dt>
                <dd className="text-title-md text-on-surface">{formatTime(ticket.startsAt)}</dd>
              </div>
            </dl>
            <div className="flex min-w-0 items-center gap-3 border-t border-outline-variant pt-4">
              <span
                aria-hidden="true"
                className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-primary-container text-label-lg text-on-primary-container"
              >
                {initials(ticket.holderName)}
              </span>
              <p className="min-w-0 text-title-md break-words text-on-surface">
                {ticket.holderName}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-dashed border-outline-variant bg-surface-container-low px-5 py-5">
            <div className="grid min-w-0 flex-1 basis-40 gap-1">
              <p className="font-mono text-mono-md tracking-wide text-on-surface-variant uppercase">
                Ticket stub
              </p>
              <p className="text-body-md text-on-surface-variant">
                Show this code at the entrance.
              </p>
            </div>
            <div className="mx-auto rounded-lg border border-outline-variant bg-white p-2 sm:mx-0">
              <QrTicket
                token={ticket.token}
                size={160}
                className="max-w-full p-1"
                title={`QR ticket for ${ticket.eventTitle}`}
              />
            </div>
          </div>
        </article>
        <Button asChild size="lg" className="min-h-11 w-full">
          <Link to="/my-tickets">My tickets</Link>
        </Button>
      </div>
    );
  }

  return (
    <PublicLayout width="max-w-md">
      {storageFailed ? (
        <Alert variant="warning" className="mb-4" data-testid="ticket-storage-failed">
          <AlertDescription>
            <p>{TICKET_STORAGE_FAILED_MESSAGE}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {body}
    </PublicLayout>
  );
}
