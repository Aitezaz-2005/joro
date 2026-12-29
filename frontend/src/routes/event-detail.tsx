import { CalendarX } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import { PageHeader } from "@/components/page-header";
import { ConfirmDialog } from "@/components/rbac";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, eventErrorMessage } from "@/lib/api/errors";
import {
  useEvent,
  useTransitionEvent,
  type EventModel,
  type EventTransition,
} from "@/lib/api/events";
import { useMyAccess } from "@/lib/api/permissions";
import { formatMinor } from "@/lib/events/money";
import { eventDisplayState } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";
import { orgPath } from "@/lib/org/paths";

const REASON_MIN = 3;
const REASON_MAX = 500;

const FORMAT_LABELS: Record<EventModel["format"], string> = {
  physical: "In person",
  online: "Online",
  hybrid: "Hybrid",
};

const VISIBILITY_LABELS: Record<EventModel["visibility"], string> = {
  public: "Public",
  members_only: "Members only",
};

const CONFIRM_COPY: Record<
  Exclude<EventTransition, "cancel">,
  { title: string; confirm: string; consequence: string }
> = {
  publish: {
    title: "Publish event",
    confirm: "Publish",
    consequence: "Members will be able to see this event and register for it.",
  },
  complete: {
    title: "Complete event",
    confirm: "Complete",
    consequence: "The event will be marked as completed and can no longer be edited.",
  },
  archive: {
    title: "Archive event",
    confirm: "Archive",
    consequence: "The event will be archived and can no longer be changed.",
  },
};

function isStatus(error: unknown, status: number): boolean {
  return error instanceof ApiError && error.status === status;
}

/** Which actions the event state allows. Permissions are applied separately. */
function allowedEventActions(event: Pick<EventModel, "status" | "ends_at">, now = Date.now()) {
  const ended = new Date(event.ends_at).getTime() <= now;
  return {
    edit: event.status === "draft" || event.status === "published",
    publish: event.status === "draft",
    cancel: event.status === "draft" || event.status === "published",
    complete: event.status === "published" && ended,
    archive: event.status === "completed" || event.status === "cancelled",
  };
}

function CancelDialog({
  open,
  onOpenChange,
  pending,
  error,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pending: boolean;
  error: string | null;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const trimmed = reason.trim();
  const invalid = trimmed.length < REASON_MIN || trimmed.length > REASON_MAX;

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (pending) return;
        if (!next) {
          setReason("");
          setTouched(false);
        }
        onOpenChange(next);
      }}
    >
      <AlertDialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <AlertDialogHeader>
          <AlertDialogTitle>Cancel event</AlertDialogTitle>
          <AlertDialogDescription>
            The event will be cancelled and registration will close. This cannot be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="grid gap-2">
          <Label htmlFor="cancel-reason">Reason for cancelling</Label>
          <Textarea
            id="cancel-reason"
            value={reason}
            maxLength={REASON_MAX}
            disabled={pending}
            aria-invalid={touched && invalid}
            aria-describedby="cancel-reason-hint"
            onChange={(e) => setReason(e.target.value)}
            onBlur={() => setTouched(true)}
          />
          <p
            id="cancel-reason-hint"
            className={
              touched && invalid
                ? "text-body-md text-error"
                : "text-body-md text-on-surface-variant"
            }
          >
            Enter {REASON_MIN} to {REASON_MAX} characters.
          </p>
          {error ? (
            <p role="alert" className="text-body-md text-error">
              {error}
            </p>
          ) : null}
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={pending}>Keep event</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            disabled={pending}
            aria-busy={pending || undefined}
            onClick={(e) => {
              e.preventDefault();
              setTouched(true);
              if (!invalid && !pending) onConfirm(trimmed);
            }}
          >
            Cancel event
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function EventDetail({
  organizationId,
  event,
  permissions,
}: {
  organizationId: string;
  event: EventModel;
  permissions: readonly string[];
}) {
  const transition = useTransitionEvent(organizationId, event.id);
  const [confirming, setConfirming] = useState<Exclude<EventTransition, "cancel"> | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const canManage = permissions.includes("events.manage");
  const canPublish = permissions.includes("events.publish");
  const allowed = allowedEventActions(event);
  const state = eventDisplayState(event);

  const showEdit = canManage && allowed.edit;
  const showPublish = canPublish && allowed.publish;
  const showCancel = canManage && allowed.cancel;
  const showComplete = canManage && allowed.complete;
  const showArchive = canManage && allowed.archive;
  const showParticipants = permissions.includes("registrations.view");
  const showAttendance =
    permissions.includes("attendance.view") || permissions.includes("attendance.scan");

  function run(action: EventTransition, reason?: string) {
    setActionError(null);
    transition.mutate(
      { action, reason },
      {
        onSuccess: () => {
          setConfirming(null);
          setCancelling(false);
        },
        onError: (error) => {
          const message = eventErrorMessage(error instanceof ApiError ? error.code : null);
          setConfirming(null);
          setActionError(message);
        },
      },
    );
  }

  const copy = confirming ? CONFIRM_COPY[confirming] : null;
  const cancelError = cancelling ? actionError : null;

  const actions = (
    <>
      {showPublish ? (
        <Button
          type="button"
          className="min-h-10"
          disabled={transition.isPending}
          onClick={() => {
            setActionError(null);
            setConfirming("publish");
          }}
        >
          Publish
        </Button>
      ) : null}
      {showComplete ? (
        <Button
          type="button"
          className="min-h-10"
          disabled={transition.isPending}
          onClick={() => {
            setActionError(null);
            setConfirming("complete");
          }}
        >
          Complete
        </Button>
      ) : null}
      {showEdit ? (
        <Button asChild variant="outline" className="min-h-10">
          <Link to={orgPath(organizationId, `events/${encodeURIComponent(event.id)}/edit`)}>
            Edit
          </Link>
        </Button>
      ) : null}
      {showArchive ? (
        <Button
          type="button"
          variant="outline"
          className="min-h-10"
          disabled={transition.isPending}
          onClick={() => {
            setActionError(null);
            setConfirming("archive");
          }}
        >
          Archive
        </Button>
      ) : null}
      {showCancel ? (
        <Button
          type="button"
          variant="outline"
          className="min-h-10"
          disabled={transition.isPending}
          onClick={() => {
            setActionError(null);
            setCancelling(true);
          }}
        >
          Cancel event
        </Button>
      ) : null}
    </>
  );

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="event-heading"
        title={event.title}
        eyebrow={<StatusBadge tone={state.tone}>{state.label}</StatusBadge>}
        actions={actions}
      />

      {actionError && !cancelling ? (
        <p role="alert" className="text-body-md text-error">
          {actionError}
        </p>
      ) : null}

      {event.status === "cancelled" && event.cancel_reason ? (
        <p className="rounded-lg border border-outline-variant bg-surface p-4 text-body-md text-on-surface">
          <span className="text-label-lg">Cancelled: </span>
          {event.cancel_reason}
        </p>
      ) : null}

      <section aria-labelledby="event-details-heading" className="grid gap-3">
        <h2 id="event-details-heading" className="text-title-lg text-on-surface">
          Details
        </h2>
        <dl className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4 sm:grid-cols-2">
          <DetailItem label="Starts">
            <time dateTime={event.starts_at}>{formatDateTime(event.starts_at)}</time>
          </DetailItem>
          <DetailItem label="Ends">
            <time dateTime={event.ends_at}>{formatDateTime(event.ends_at)}</time>
          </DetailItem>
          <DetailItem label="Format">{FORMAT_LABELS[event.format]}</DetailItem>
          <DetailItem label="Visibility">{VISIBILITY_LABELS[event.visibility]}</DetailItem>
          {event.location ? <DetailItem label="Location">{event.location}</DetailItem> : null}
          {event.online_url ? (
            <DetailItem label="Online link">
              <a
                href={event.online_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary underline-offset-4 hover:underline"
              >
                {event.online_url}
              </a>
            </DetailItem>
          ) : null}
          <DetailItem label="Registration opens">
            <time dateTime={event.registration_opens_at}>
              {formatDateTime(event.registration_opens_at)}
            </time>
          </DetailItem>
          <DetailItem label="Registration closes">
            <time dateTime={event.registration_closes_at}>
              {formatDateTime(event.registration_closes_at)}
            </time>
          </DetailItem>
        </dl>
        {event.description ? (
          <p className="max-w-3xl text-body-lg break-words whitespace-pre-line text-on-surface">
            {event.description}
          </p>
        ) : null}
      </section>

      <section aria-labelledby="event-tickets-heading" className="grid gap-3">
        <h2 id="event-tickets-heading" className="text-title-lg text-on-surface">
          Ticket types
        </h2>
        {event.ticket_types.length === 0 ? (
          <p className="text-body-md text-on-surface-variant">No ticket types yet.</p>
        ) : (
          <ul className="grid gap-2" data-testid="ticket-types">
            {event.ticket_types.map((ticket) => (
              <li
                key={ticket.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-outline-variant bg-surface p-4"
              >
                <div className="grid min-w-0 gap-0.5">
                  <span className="text-title-md break-words text-on-surface">{ticket.name}</span>
                  <span className="text-body-md text-on-surface-variant">
                    {ticket.price_minor === 0
                      ? "Free"
                      : formatMinor(ticket.price_minor, ticket.currency)}
                    {ticket.capacity != null ? ` · ${ticket.capacity} places` : ""}
                  </span>
                </div>
                {ticket.is_active === false ? (
                  <StatusBadge tone="neutral">Inactive</StatusBadge>
                ) : !ticket.is_available ? (
                  <StatusBadge tone="warning">Unavailable</StatusBadge>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      {showParticipants || showAttendance ? (
        <nav aria-label="Event sections" className="flex flex-wrap gap-2">
          {showParticipants ? (
            <Button asChild variant="outline" className="min-h-10">
              <Link
                to={orgPath(organizationId, `events/${encodeURIComponent(event.id)}/registrations`)}
              >
                Participants
              </Link>
            </Button>
          ) : null}
          {showAttendance ? (
            <Button asChild variant="outline" className="min-h-10">
              <Link
                to={orgPath(organizationId, `events/${encodeURIComponent(event.id)}/attendance`)}
              >
                Attendance
              </Link>
            </Button>
          ) : null}
        </nav>
      ) : null}

      {confirming && copy ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => {
            if (!open) setConfirming(null);
          }}
          title={copy.title}
          consequence={copy.consequence}
          confirmLabel={copy.confirm}
          destructive={false}
          pending={transition.isPending}
          onConfirm={() => run(confirming)}
        />
      ) : null}
      <CancelDialog
        open={cancelling}
        onOpenChange={(open) => {
          setCancelling(open);
          if (!open) setActionError(null);
        }}
        pending={transition.isPending}
        error={cancelError}
        onConfirm={(reason) => run("cancel", reason)}
      />
    </div>
  );
}

function DetailItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid min-w-0 gap-0.5">
      <dt className="text-label-md text-on-surface-variant">{label}</dt>
      <dd className="text-body-md break-words text-on-surface">{children}</dd>
    </div>
  );
}

export function EventDetailRoute() {
  const { organizationId, eventId } = useParams<{ organizationId: string; eventId: string }>();
  const access = useMyAccess(organizationId);
  const query = useEvent(organizationId, eventId);

  if (!organizationId || !eventId || access.isPending || query.isPending) {
    return <LoadingState label="Loading event…" />;
  }

  const failure = query.error ?? access.error;
  if (query.isError || access.isError) {
    if (isStatus(failure, 403)) return <PermissionDeniedState testId="event-denied" />;
    if (isStatus(failure, 404)) {
      return (
        <EmptyState
          testId="event-not-found"
          icon={CalendarX}
          title="Event not found"
          description="It may have been removed, or you may not have access to it."
          action={
            <Button asChild variant="outline" className="min-h-10">
              <Link to={orgPath(organizationId, "events")}>Back to events</Link>
            </Button>
          }
        />
      );
    }
    return (
      <ErrorState
        testId="event-error"
        title="Could not load the event"
        onRetry={() => {
          if (query.isError) void query.refetch();
          if (access.isError) void access.refetch();
        }}
      />
    );
  }

  return (
    <EventDetail
      organizationId={organizationId}
      event={query.data}
      permissions={access.data.permissions}
    />
  );
}
