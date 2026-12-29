import { CalendarX, Clock, MapPin } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { BrandMark } from "@/components/brand";
import { QrTicket } from "@/components/qr-ticket";
import { SiteFooter } from "@/components/site-footer";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError, eventErrorMessage } from "@/lib/api/errors";
import {
  useEvent,
  usePublicEvent,
  useRegisterForEvent,
  type EventModel,
  type PublicEvent,
  type RegistrationCreated,
} from "@/lib/api/events";
import { useMyOrganizations } from "@/lib/api/organizations";
import { useSession } from "@/lib/auth/session-store";
import { formatMinor } from "@/lib/events/money";
import { eventDisplayState } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";

const FORMAT_LABELS: Record<PublicEvent["format"], string> = {
  physical: "In person",
  online: "Online",
  hybrid: "Hybrid",
};

/** Only http(s) links are rendered as links. */
function safeHttpUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

/** Why the register button is disabled, or null when registration is possible. */
function unavailableReason(
  event: PublicEvent,
  member: Pick<EventModel, "status"> | undefined,
): string | null {
  if (member?.status === "cancelled") return "This event has been cancelled.";
  if (event.timing_state === "ended") return "This event has ended.";
  if (event.registration_state === "registration_upcoming") {
    return "Registration is not open yet.";
  }
  if (event.registration_state === "registration_closed") return "Registration is closed.";
  if (!event.ticket_types.some((t) => t.is_available)) {
    return "This event is full or has no tickets on sale.";
  }
  return null;
}

function SignInPrompt() {
  const location = useLocation();
  const next = encodeURIComponent(location.pathname + location.search);
  return (
    <div data-testid="public-event-sign-in" className="grid gap-3">
      <p className="text-body-md text-on-surface-variant">Sign in to register for this event.</p>
      <Button asChild className="min-h-10 w-full sm:w-fit">
        <Link to={`/sign-in?next=${next}`}>Sign in</Link>
      </Button>
    </div>
  );
}

function RegistrationResult({ result }: { result: RegistrationCreated }) {
  if (result.status === "confirmed" && result.ticket_token) {
    return (
      <div data-testid="public-event-ticket" className="grid justify-items-start gap-3">
        <StatusBadge tone="success">Registered</StatusBadge>
        <p className="text-body-md text-on-surface">
          You are registered. Show this QR code at the door.
        </p>
        <QrTicket token={result.ticket_token} size={200} title="Your ticket QR code" />
        <Link className="text-body-md text-primary underline" to="/my-tickets">
          View in My tickets
        </Link>
      </div>
    );
  }
  if (result.status === "pending_payment") {
    return (
      <div data-testid="public-event-pending" className="grid gap-2">
        <StatusBadge tone="warning">Pending payment</StatusBadge>
        <p className="text-body-md text-on-surface-variant">
          Your place is reserved. Payment verification is not available yet, so no ticket has been
          issued.
        </p>
      </div>
    );
  }
  return (
    <div className="grid gap-2">
      <StatusBadge tone="success">Registered</StatusBadge>
      <Link className="text-body-md text-primary underline" to="/my-tickets">
        View in My tickets
      </Link>
    </div>
  );
}

function RegisterPanel({
  organizationId,
  eventId,
  publicEvent,
}: {
  organizationId: string;
  eventId: string;
  publicEvent: PublicEvent;
}) {
  const detail = useEvent(organizationId, eventId);
  const register = useRegisterForEvent(organizationId, eventId);
  const [selected, setSelected] = useState<string | null>(null);
  const [result, setResult] = useState<RegistrationCreated | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (result) return <RegistrationResult result={result} />;
  if (detail.isPending) return <LoadingState label="Loading registration..." />;
  if (detail.isError) {
    return (
      <ErrorState
        testId="public-event-register-error"
        title="Could not load registration"
        description={eventErrorMessage(detail.error instanceof ApiError ? detail.error.code : null)}
        onRetry={() => void detail.refetch()}
      />
    );
  }

  const event = detail.data;
  if (event.my_registration_id) {
    return (
      <div data-testid="public-event-already" className="grid gap-2">
        <StatusBadge tone="success">Registered</StatusBadge>
        <p className="text-body-md text-on-surface-variant">You are registered for this event.</p>
        <Link className="text-body-md text-primary underline" to="/my-tickets">
          View in My tickets
        </Link>
      </div>
    );
  }

  const reason = unavailableReason(publicEvent, event);
  const available = event.ticket_types.filter((t) => t.is_available && t.is_active !== false);
  const ticketId = selected ?? available[0]?.id ?? null;
  const disabled = reason !== null || ticketId === null || register.isPending;
  const url = safeHttpUrl(event.online_url);

  function submit() {
    if (!ticketId) return;
    setError(null);
    register.mutate(ticketId, {
      onSuccess: (data) => setResult(data),
      onError: (err) =>
        setError(eventErrorMessage(err instanceof ApiError ? err.code : "network_error")),
    });
  }

  return (
    <div className="grid gap-4">
      {url ? (
        <p className="text-body-md break-words text-on-surface">
          Online link:{" "}
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary underline"
          >
            {url}
          </a>
        </p>
      ) : null}
      {available.length > 1 ? (
        <fieldset className="grid gap-2">
          <legend className="text-label-lg text-on-surface">Ticket type</legend>
          {available.map((t) => (
            <label key={t.id} className="flex min-h-10 items-center gap-2 text-body-md">
              <input
                type="radio"
                name="ticket-type"
                className="size-4"
                checked={ticketId === t.id}
                onChange={() => setSelected(t.id)}
              />
              <span className="break-words">
                {t.name} ({t.price_minor === 0 ? "Free" : formatMinor(t.price_minor, t.currency)})
              </span>
            </label>
          ))}
        </fieldset>
      ) : null}
      <Button
        type="button"
        className="min-h-10 w-full sm:w-fit"
        disabled={disabled}
        aria-describedby={reason ? "public-event-reason" : undefined}
        onClick={submit}
      >
        {register.isPending ? "Registering..." : "Register"}
      </Button>
      {reason ? (
        <p id="public-event-reason" className="text-body-sm text-on-surface-variant">
          {reason}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-body-sm text-error">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function MemberAction({
  slug,
  eventId,
  publicEvent,
}: {
  slug: string;
  eventId: string;
  publicEvent: PublicEvent;
}) {
  const organizations = useMyOrganizations();
  if (organizations.isPending) return <LoadingState label="Checking your membership..." />;
  if (organizations.isError) {
    return (
      <ErrorState
        testId="public-event-membership-error"
        title="Could not check your membership"
        onRetry={() => void organizations.refetch()}
      />
    );
  }
  const organization = organizations.data.items.find((o) => o.slug === slug);
  if (!organization) {
    return (
      <div data-testid="public-event-join" className="grid gap-3">
        <p className="text-body-md text-on-surface-variant">
          Join this organization to register for its events.
        </p>
        <Button asChild className="min-h-10 w-full sm:w-fit">
          <Link to="/organizations/join">Join organization</Link>
        </Button>
      </div>
    );
  }
  return (
    <RegisterPanel organizationId={organization.id} eventId={eventId} publicEvent={publicEvent} />
  );
}

function ActionArea({
  slug,
  eventId,
  event,
}: {
  slug: string;
  eventId: string;
  event: PublicEvent;
}) {
  const { status } = useSession();
  if (status === "loading") return <LoadingState label="Loading..." />;
  if (status === "unauthenticated") return <SignInPrompt />;
  return <MemberAction slug={slug} eventId={eventId} publicEvent={event} />;
}

function EventBody({
  slug,
  eventId,
  event,
}: {
  slug: string;
  eventId: string;
  event: PublicEvent;
}) {
  const state =
    event.timing_state !== null
      ? eventDisplayState({
          status: "published",
          registration_state: event.registration_state,
          timing_state: event.timing_state,
        })
      : event.registration_state
        ? eventDisplayState({
            status: "published",
            registration_state: event.registration_state,
            timing_state: null,
          })
        : null;
  return (
    <article className="grid gap-6">
      <header className="grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone="primary">{FORMAT_LABELS[event.format]}</StatusBadge>
          {state ? <StatusBadge tone={state.tone}>{state.label}</StatusBadge> : null}
        </div>
        <h1 className="text-headline-lg break-words text-on-surface">{event.title}</h1>
        <p className="flex items-start gap-2 text-body-md text-on-surface-variant">
          <Clock aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            {formatDateTime(event.starts_at)} to {formatDateTime(event.ends_at)}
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
      <section aria-labelledby="public-event-tickets" className="grid gap-2">
        <h2 id="public-event-tickets" className="text-title-lg text-on-surface">
          Tickets
        </h2>
        <ul className="grid gap-2">
          {event.ticket_types.map((t) => (
            <li
              key={t.name}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-outline-variant bg-surface p-3"
            >
              <span className="min-w-0 break-words text-body-md text-on-surface">{t.name}</span>
              <span className="text-body-md text-on-surface-variant">
                {t.price_minor === 0 ? "Free" : formatMinor(t.price_minor, t.currency)}
                {t.is_available ? "" : " (unavailable)"}
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section
        aria-labelledby="public-event-register"
        className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4"
      >
        <h2 id="public-event-register" className="text-title-lg text-on-surface">
          Registration
        </h2>
        <ActionArea slug={slug} eventId={eventId} event={event} />
      </section>
    </article>
  );
}

export function PublicEventRoute() {
  const { slug, eventId } = useParams();
  const query = usePublicEvent(slug, eventId);

  let content;
  if (
    !slug ||
    !eventId ||
    (query.isError && query.error instanceof ApiError && query.error.status === 404)
  ) {
    content = (
      <EmptyState
        testId="public-event-not-found"
        icon={CalendarX}
        title="Event not found"
        description="This event does not exist or is not public."
      />
    );
  } else if (query.isPending) {
    content = <LoadingState label="Loading event..." />;
  } else if (query.isError) {
    content = (
      <ErrorState
        testId="public-event-error"
        title="Could not load this event"
        onRetry={() => void query.refetch()}
      />
    );
  } else {
    content = <EventBody slug={slug} eventId={eventId} event={query.data} />;
  }

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="border-b border-outline-variant bg-surface px-4 py-2">
        <BrandMark />
      </header>
      <main className="mx-auto w-full max-w-2xl flex-1 px-4 py-6">{content}</main>
      <SiteFooter />
    </div>
  );
}
