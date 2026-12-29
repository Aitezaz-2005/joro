import { Ticket } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { PageHeader } from "@/components/page-header";
import { PublicLayout } from "@/components/public-layout";
import { EmptyState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { formatDateTime } from "@/lib/events/time";
import { loadTickets, removeTicket, type DeviceTicket } from "@/lib/tickets/device-tickets";

/** Tickets saved on this device only. Nothing is read from the server. */
export function MyTicketsRoute() {
  const [tickets, setTickets] = useState<DeviceTicket[]>(() => loadTickets());

  function remove(token: string) {
    removeTicket(token);
    setTickets(loadTickets());
  }

  return (
    <PublicLayout width="max-w-2xl">
      <div className="grid gap-6">
        <PageHeader
          titleId="my-tickets-heading"
          title="My tickets"
          description="Tickets saved on this device. Clear your browser data and they are gone, so keep your ticket links."
        />
        {tickets.length === 0 ? (
          <EmptyState
            testId="my-tickets-empty"
            icon={Ticket}
            title="No tickets on this device"
            description="Register for an event and your ticket appears here."
            action={
              <Button asChild className="min-h-10">
                <Link to="/explore">Explore events</Link>
              </Button>
            }
          />
        ) : (
          <ul aria-label="Your tickets" className="grid gap-3" data-testid="my-tickets-list">
            {tickets.map((ticket) => (
              <li
                key={ticket.token}
                className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4 shadow-card sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center"
              >
                <div className="grid min-w-0 gap-1">
                  <h2 className="text-title-md break-words text-on-surface">{ticket.eventTitle}</h2>
                  <p className="text-body-md break-words text-on-surface-variant">
                    {ticket.holderName} ·{" "}
                    <time dateTime={ticket.startsAt}>{formatDateTime(ticket.startsAt)}</time>
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button asChild className="min-h-10 flex-1 sm:flex-none">
                    <Link
                      to={`/tickets/${encodeURIComponent(ticket.token)}`}
                      aria-label={`Show ticket for ${ticket.eventTitle}`}
                    >
                      Show ticket
                    </Link>
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-10 flex-1 sm:flex-none"
                    aria-label={`Remove ${ticket.eventTitle}`}
                    onClick={() => remove(ticket.token)}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </PublicLayout>
  );
}
