import { useState } from "react";

import { ClipboardCheck } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, LoadingState, PermissionDeniedState } from "@/components/states";
import { OrganizationStatusBadge } from "@/components/status-badge";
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
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/errors";
import {
  useDecideOrganization,
  usePlatformOrganizations,
  type PlatformOrganization,
} from "@/lib/api/platform";
import { decisionSchema, REASON_MAX } from "@/lib/org/schemas";
import {
  allowedDecisions,
  REASON_REQUIRED,
  type Decision,
  type OrganizationStatus,
} from "@/lib/org/transitions";

const ALL = "all";
const STATUS_FILTERS: readonly OrganizationStatus[] = [
  "pending",
  "approved",
  "rejected",
  "suspended",
];
const GENERIC_ERROR = "Something went wrong. Try again.";

const DECISION_LABEL: Record<Decision, string> = {
  approve: "Approve",
  reject: "Reject",
  suspend: "Suspend",
  reinstate: "Reinstate",
};

const STATUS_LABEL: Record<OrganizationStatus, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  suspended: "Suspended",
};

type PendingDecision = { organization: PlatformOrganization; decision: Decision };

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toISOString().slice(0, 10);
}

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && error.code === "forbidden";
}

export function PlatformOrganizationsRoute() {
  const [filter, setFilter] = useState<string>("pending");
  const [target, setTarget] = useState<PendingDecision | null>(null);
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const list = usePlatformOrganizations(
    filter === ALL ? {} : { status: filter as OrganizationStatus },
  );
  const decide = useDecideOrganization();

  function closeDialog() {
    setTarget(null);
    setReason("");
    setReasonError(null);
  }

  async function submit(
    organization: PlatformOrganization,
    decision: Decision,
    reasonText?: string,
  ) {
    setActionError(null);
    const parsed = decisionSchema.safeParse(
      reasonText === undefined ? { decision } : { decision, reason: reasonText },
    );
    if (!parsed.success) {
      setReasonError(parsed.error.issues[0]?.message ?? "Enter a reason.");
      return;
    }
    try {
      await decide.mutateAsync({ organizationId: organization.id, ...parsed.data });
      closeDialog();
    } catch (error) {
      closeDialog();
      if (
        error instanceof ApiError &&
        error.status === 409 &&
        error.code === "invalid_transition"
      ) {
        setActionError(
          `${organization.name} is no longer in a state that allows this decision. The list has been refreshed.`,
        );
        void list.refetch();
      } else if (isForbidden(error)) {
        setActionError("You do not have permission to decide on organizations.");
      } else {
        setActionError(GENERIC_ERROR);
      }
    }
  }

  function choose(organization: PlatformOrganization, decision: Decision) {
    if (REASON_REQUIRED.has(decision)) {
      setActionError(null);
      setReason("");
      setReasonError(null);
      setTarget({ organization, decision });
    } else {
      void submit(organization, decision);
    }
  }

  let body;
  if (list.isPending) {
    body = <LoadingState label="Loading organizations..." />;
  } else if (list.isError && isForbidden(list.error)) {
    body = (
      <PermissionDeniedState
        testId="permission-denied"
        title="Permission denied"
        description="Only Platform Administrators can review organizations."
      />
    );
  } else if (list.isError) {
    body = <ErrorState title="Could not load organizations" onRetry={() => void list.refetch()} />;
  } else if (list.data.length === 0) {
    body = (
      <EmptyState
        testId="empty-state"
        icon={ClipboardCheck}
        title={
          filter === ALL
            ? "No organizations have applied yet."
            : `No ${STATUS_LABEL[filter as OrganizationStatus].toLowerCase()} organizations.`
        }
      />
    );
  } else {
    body = (
      // One table for every width. Below 768 px each row stacks into a card, so the decision
      // buttons stay visible without sideways scrolling. Explicit roles keep the table semantics
      // when the display changes.
      <div className="overflow-hidden rounded-lg border border-outline-variant bg-surface shadow-card">
        <table role="table" className="block w-full text-left text-body-md md:table">
          <caption className="sr-only">Organizations</caption>
          <thead
            role="rowgroup"
            className="bg-surface-container-low text-label-md text-on-surface-variant max-md:sr-only"
          >
            <tr role="row" className="border-b border-outline-variant">
              <th role="columnheader" scope="col" className="px-4 py-3 font-semibold">
                Name
              </th>
              <th role="columnheader" scope="col" className="px-4 py-3 font-semibold">
                Category
              </th>
              <th role="columnheader" scope="col" className="px-4 py-3 font-semibold">
                Status
              </th>
              <th role="columnheader" scope="col" className="px-4 py-3 font-semibold">
                Applied
              </th>
              <th role="columnheader" scope="col" className="px-4 py-3 font-semibold">
                Decisions
              </th>
            </tr>
          </thead>
          <tbody role="rowgroup" className="block md:table-row-group">
            {list.data.map((organization) => (
              <tr
                role="row"
                key={organization.id}
                className="grid gap-3 border-b border-outline-variant p-4 align-top last:border-b-0 md:table-row md:p-0"
              >
                <th
                  role="rowheader"
                  scope="row"
                  className="block font-normal md:table-cell md:px-4 md:py-4"
                >
                  <span className="block text-title-md break-words text-on-surface">
                    {organization.name}
                  </span>
                  <span className="block font-mono text-mono-md break-all text-on-surface-variant">
                    {organization.slug}
                  </span>
                </th>
                <td
                  role="cell"
                  className="block text-on-surface-variant md:table-cell md:px-4 md:py-4"
                >
                  <span className="text-label-md md:sr-only">Category: </span>
                  {organization.category_label}
                </td>
                <td role="cell" className="block md:table-cell md:px-4 md:py-4">
                  <OrganizationStatusBadge
                    status={organization.status}
                    label={STATUS_LABEL[organization.status]}
                  />
                  {organization.status_reason ? (
                    <span className="mt-1 block text-label-sm break-words text-on-surface-variant md:max-w-56">
                      {organization.status_reason}
                    </span>
                  ) : null}
                </td>
                <td
                  role="cell"
                  className="block font-mono text-mono-md whitespace-nowrap text-on-surface-variant md:table-cell md:px-4 md:py-4"
                >
                  <span className="font-sans text-label-md md:sr-only">Applied </span>
                  {formatDate(organization.created_at)}
                </td>
                <td role="cell" className="block md:table-cell md:px-4 md:py-4">
                  <div className="flex flex-wrap gap-2">
                    {allowedDecisions(organization.status).map((decision) => (
                      <Button
                        key={decision}
                        type="button"
                        size="sm"
                        className="h-10 flex-1 md:h-9 md:flex-none"
                        variant={
                          decision === "reject" || decision === "suspend" ? "outline" : "default"
                        }
                        disabled={decide.isPending}
                        aria-label={`${DECISION_LABEL[decision]} ${organization.name}`}
                        onClick={() => choose(organization, decision)}
                      >
                        {DECISION_LABEL[decision]}
                      </Button>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <AppShell>
      <div className="grid gap-6">
        <PageHeader
          title="Organizations waiting for approval"
          description="Approve or decline new organizations. Change the status filter to suspend or reinstate."
        />
        <div className="grid max-w-xs gap-2">
          <Label htmlFor="status-filter">Status</Label>
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger id="status-filter" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All statuses</SelectItem>
              {STATUS_FILTERS.map((status) => (
                <SelectItem key={status} value={status}>
                  {STATUS_LABEL[status]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {actionError ? (
          <Alert variant="destructive" role="alert" data-testid="action-error">
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        ) : null}
        {body}
      </div>
      <AlertDialog
        open={target !== null}
        onOpenChange={(open) => {
          if (!open && !decide.isPending) closeDialog();
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {target ? `${DECISION_LABEL[target.decision]} ${target.organization.name}?` : ""}
            </AlertDialogTitle>
            <AlertDialogDescription>
              Enter a reason. It is recorded and shown to the organization owner.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="decision-reason">Reason</Label>
            <Textarea
              id="decision-reason"
              value={reason}
              maxLength={REASON_MAX}
              aria-invalid={reasonError ? true : undefined}
              aria-describedby={reasonError ? "decision-reason-error" : undefined}
              disabled={decide.isPending}
              onChange={(event) => {
                setReason(event.target.value);
                setReasonError(null);
              }}
            />
            {reasonError ? (
              <p id="decision-reason-error" role="alert" className="text-sm text-destructive">
                {reasonError}
              </p>
            ) : null}
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={decide.isPending}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={decide.isPending}
              onClick={(event) => {
                // Keep the dialog open until the request settles.
                event.preventDefault();
                if (target) void submit(target.organization, target.decision, reason);
              }}
            >
              {decide.isPending
                ? "Saving..."
                : target
                  ? DECISION_LABEL[target.decision]
                  : "Confirm"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AppShell>
  );
}
