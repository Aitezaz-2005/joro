import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router";

import { ManualCodeForm } from "@/components/manual-code-form";
import { PageHeader } from "@/components/page-header";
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
  useEventAttendance,
  useManualCheckIn,
  useReverseCheckIn,
  useScanCheckIn,
  type AttendanceParticipant,
} from "@/lib/api/events";
import { useMyAccess } from "@/lib/api/permissions";
import { REGISTRATION_STATUS_LABELS } from "@/lib/events/state-labels";
import { formatDateTime } from "@/lib/events/time";
import { orgPath } from "@/lib/org/paths";

// The scanner and its QR decoder load only when the check-in screen opens.
const QrScanner = lazy(async () => ({
  default: (await import("@/components/qr-scanner")).QrScanner,
}));

const PAGE_SIZE = 20;
const REASON_MIN = 3;
const REASON_MAX = 500;

type ScanOutcome =
  | { kind: "success"; name: string; ticketType: string; at: string }
  | { kind: "error"; code: string | null };

/** Heading shown for each rejected-scan code. Each code has its own panel. */
const ERROR_TITLES: Record<string, string> = {
  ticket_already_used: "Ticket already used",
  ticket_not_found: "Ticket not recognised",
  event_not_open_for_check_in: "Check-in is closed",
};

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

function errorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}

function ScanResult({ outcome }: { outcome: ScanOutcome }) {
  if (outcome.kind === "success") {
    return (
      <div
        role="status"
        data-testid="scan-result-success"
        className="grid gap-1 rounded-lg border border-outline-variant bg-primary-container p-4 text-on-primary-container"
      >
        <p className="text-title-md">Checked in</p>
        <p className="text-body-lg break-words">{outcome.name}</p>
        <p className="text-body-md break-words">
          {outcome.ticketType}
          {" · "}
          <time dateTime={outcome.at}>{formatDateTime(outcome.at)}</time>
        </p>
      </div>
    );
  }
  const title = (outcome.code && ERROR_TITLES[outcome.code]) || "Check-in failed";
  return (
    <div
      role="alert"
      data-testid={`scan-result-${outcome.code ?? "error"}`}
      className="grid gap-1 rounded-lg border border-error bg-surface p-4"
    >
      <p className="text-title-md break-words text-error">{title}</p>
      <p className="text-body-md break-words text-on-surface">{eventErrorMessage(outcome.code)}</p>
    </div>
  );
}

function ReverseDialog({
  target,
  pending,
  error,
  onClose,
  onConfirm,
}: {
  target: AttendanceParticipant | null;
  pending: boolean;
  error: string | null;
  onClose: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const trimmed = reason.trim();
  const invalid = trimmed.length < REASON_MIN || trimmed.length > REASON_MAX;

  function close() {
    setReason("");
    setTouched(false);
    onClose();
  }

  return (
    <AlertDialog
      open={target !== null}
      onOpenChange={(next) => {
        if (pending) return;
        if (!next) close();
      }}
    >
      <AlertDialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <AlertDialogHeader>
          <AlertDialogTitle>Reverse check-in</AlertDialogTitle>
          <AlertDialogDescription>
            {target
              ? `The check-in of ${target.display_name} will be marked as reversed. The record is kept.`
              : null}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="grid gap-2">
          <Label htmlFor="reverse-reason">Reason for reversing</Label>
          <Textarea
            id="reverse-reason"
            value={reason}
            maxLength={REASON_MAX}
            disabled={pending}
            aria-invalid={touched && invalid}
            aria-describedby="reverse-reason-hint"
            onChange={(e) => setReason(e.target.value)}
            onBlur={() => setTouched(true)}
          />
          <p
            id="reverse-reason-hint"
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
          <AlertDialogCancel disabled={pending}>Keep check-in</AlertDialogCancel>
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
            Reverse check-in
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function ParticipantRow({
  participant,
  canScan,
  canReverse,
  busy,
  onMark,
  onReverse,
}: {
  participant: AttendanceParticipant;
  canScan: boolean;
  canReverse: boolean;
  busy: boolean;
  onMark: (registrationId: string) => void;
  onReverse: (participant: AttendanceParticipant) => void;
}) {
  const status = REGISTRATION_STATUS_LABELS[participant.status];
  const checkedIn = Boolean(participant.check_in_id);
  const canMark = canScan && participant.status === "confirmed" && !checkedIn;
  const canUndo = canReverse && checkedIn;

  return (
    <li className="grid gap-3 rounded-lg border border-outline-variant bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="grid min-w-0 gap-1">
          <p className="text-title-md break-words text-on-surface">{participant.display_name}</p>
          <p className="text-body-md break-words text-on-surface-variant">
            {participant.ticket_type_name}
          </p>
        </div>
        {checkedIn ? (
          <StatusBadge tone="success">Checked in</StatusBadge>
        ) : (
          <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        )}
      </div>
      {checkedIn && participant.checked_in_at ? (
        <p className="text-body-md text-on-surface-variant">
          <time dateTime={participant.checked_in_at}>
            {formatDateTime(participant.checked_in_at)}
          </time>
          {participant.check_in_method === "manual" ? " · marked by hand" : ""}
        </p>
      ) : null}
      {canMark || canUndo ? (
        <div className="flex flex-wrap gap-2">
          {canMark ? (
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              disabled={busy}
              aria-label={`Mark ${participant.display_name} as present`}
              onClick={() => onMark(participant.registration_id)}
            >
              Mark present
            </Button>
          ) : null}
          {canUndo ? (
            <Button
              type="button"
              variant="outline"
              className="min-h-10"
              disabled={busy}
              aria-label={`Reverse check-in of ${participant.display_name}`}
              onClick={() => onReverse(participant)}
            >
              Reverse
            </Button>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function AttendanceList({
  organizationId,
  eventId,
  canScan,
  canReverse,
  onOutcome,
}: {
  organizationId: string;
  eventId: string;
  canScan: boolean;
  canReverse: boolean;
  onOutcome: (outcome: ScanOutcome) => void;
}) {
  // Cursor history: index 0 is the first page (no cursor).
  const [cursors, setCursors] = useState<(string | undefined)[]>([undefined]);
  const [reversing, setReversing] = useState<AttendanceParticipant | null>(null);
  const [reverseError, setReverseError] = useState<string | null>(null);
  const pageIndex = cursors.length - 1;

  const query = useEventAttendance(organizationId, eventId, {
    limit: PAGE_SIZE,
    cursor: cursors[pageIndex],
  });
  const manual = useManualCheckIn(organizationId, eventId);
  const reverse = useReverseCheckIn(organizationId);

  function mark(registrationId: string) {
    manual.mutate(registrationId, {
      onSuccess: (result) =>
        onOutcome({
          kind: "success",
          name: result.attendee_display_name,
          ticketType: result.ticket_type_name,
          at: result.checked_in_at,
        }),
      onError: (error) => onOutcome({ kind: "error", code: errorCode(error) }),
    });
  }

  function confirmReverse(reason: string) {
    if (!reversing?.check_in_id) return;
    setReverseError(null);
    reverse.mutate(
      { checkInId: reversing.check_in_id, reason },
      {
        onSuccess: () => {
          setReversing(null);
          void query.refetch();
        },
        onError: (error) => setReverseError(eventErrorMessage(errorCode(error))),
      },
    );
  }

  if (query.isPending) return <LoadingState label="Loading attendance…" />;
  if (query.isError) {
    return isForbidden(query.error) ? (
      <PermissionDeniedState
        testId="attendance-denied"
        description="You do not have permission to view attendance for this event."
      />
    ) : (
      <ErrorState
        testId="attendance-error"
        title="Could not load attendance"
        onRetry={() => void query.refetch()}
      />
    );
  }

  const { items, next_cursor: nextCursor, ...counts } = query.data;

  return (
    <div className="grid gap-4">
      <dl
        className="grid grid-cols-3 gap-2 rounded-lg border border-outline-variant bg-surface p-4"
        data-testid="attendance-counts"
      >
        <div className="grid gap-0.5">
          <dt className="text-label-md text-on-surface-variant">Confirmed</dt>
          <dd className="text-title-lg text-on-surface">{counts.confirmed_count}</dd>
        </div>
        <div className="grid gap-0.5">
          <dt className="text-label-md text-on-surface-variant">Checked in</dt>
          <dd className="text-title-lg text-on-surface">{counts.checked_in_count}</dd>
        </div>
        <div className="grid gap-0.5">
          <dt className="text-label-md text-on-surface-variant">Not yet</dt>
          <dd className="text-title-lg text-on-surface">{counts.not_checked_in_count}</dd>
        </div>
      </dl>

      {items.length === 0 && pageIndex === 0 ? (
        <EmptyState testId="attendance-empty" title="No one has registered yet." />
      ) : (
        <ul aria-label="Participants" className="grid gap-2" data-testid="attendance-list">
          {items.map((participant) => (
            <ParticipantRow
              key={participant.registration_id}
              participant={participant}
              canScan={canScan}
              canReverse={canReverse}
              busy={manual.isPending || reverse.isPending}
              onMark={mark}
              onReverse={(p) => {
                setReverseError(null);
                setReversing(p);
              }}
            />
          ))}
        </ul>
      )}

      {pageIndex > 0 || nextCursor ? (
        <nav aria-label="Pagination" className="flex flex-wrap items-center justify-between gap-3">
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

      <ReverseDialog
        target={reversing}
        pending={reverse.isPending}
        error={reverseError}
        onClose={() => {
          setReversing(null);
          setReverseError(null);
        }}
        onConfirm={confirmReverse}
      />
    </div>
  );
}

function ScanPanel({
  organizationId,
  eventId,
  outcome,
  onOutcome,
}: {
  organizationId: string;
  eventId: string;
  outcome: ScanOutcome | null;
  onOutcome: (outcome: ScanOutcome) => void;
}) {
  const scan = useScanCheckIn(organizationId, eventId);
  const [cameraFallback, setCameraFallback] = useState(false);

  function submit(token: string) {
    if (scan.isPending) return;
    scan.mutate(token, {
      onSuccess: (result) =>
        onOutcome({
          kind: "success",
          name: result.attendee_display_name,
          ticketType: result.ticket_type_name,
          at: result.checked_in_at,
        }),
      onError: (error) => onOutcome({ kind: "error", code: errorCode(error) }),
    });
  }

  return (
    <section aria-labelledby="scan-heading" className="grid gap-4">
      <h2 id="scan-heading" className="text-title-lg text-on-surface">
        Check in
      </h2>
      {/* The result sits above the camera so it stays visible on a 320 px screen. */}
      {outcome ? <ScanResult outcome={outcome} /> : null}
      <div className="mx-auto w-full max-w-sm">
        <Suspense fallback={<LoadingState label="Starting the camera..." />}>
          <QrScanner
            onScan={submit}
            enabled={!scan.isPending}
            onFallback={() => setCameraFallback(true)}
          />
        </Suspense>
      </div>
      {cameraFallback ? (
        <p className="text-body-md text-on-surface-variant">
          The camera is not available, so enter the code by hand.
        </p>
      ) : null}
      <ManualCodeForm onSubmit={submit} pending={scan.isPending} />
    </section>
  );
}

export function EventAttendanceRoute() {
  const { organizationId, eventId } = useParams<{ organizationId: string; eventId: string }>();
  const access = useMyAccess(organizationId);
  const [outcome, setOutcome] = useState<ScanOutcome | null>(null);

  const permissions = access.data?.permissions ?? [];
  const canScan = permissions.includes("attendance.scan");
  const canView = permissions.includes("attendance.view");
  const canReverse = permissions.includes("attendance.reverse");

  let body;
  if (!organizationId || !eventId || access.isPending) {
    body = <LoadingState label="Loading attendance…" />;
  } else if (access.isError) {
    body = isForbidden(access.error) ? (
      <PermissionDeniedState testId="attendance-denied" />
    ) : (
      <ErrorState
        testId="attendance-error"
        title="Could not load your permissions"
        onRetry={() => void access.refetch()}
      />
    );
  } else if (!canScan && !canView) {
    body = (
      <PermissionDeniedState
        testId="attendance-denied"
        description="You do not have permission to view or scan attendance for this event."
      />
    );
  } else {
    body = (
      <div className="grid gap-6">
        {canScan ? (
          <ScanPanel
            organizationId={organizationId}
            eventId={eventId}
            outcome={outcome}
            onOutcome={setOutcome}
          />
        ) : null}
        {canView ? (
          <section aria-labelledby="attendance-list-heading" className="grid gap-3">
            <h2 id="attendance-list-heading" className="text-title-lg text-on-surface">
              Attendance
            </h2>
            <AttendanceList
              organizationId={organizationId}
              eventId={eventId}
              canScan={canScan}
              canReverse={canReverse}
              onOutcome={setOutcome}
            />
          </section>
        ) : null}
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        titleId="event-attendance-heading"
        title="Attendance"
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
      {body}
    </div>
  );
}
