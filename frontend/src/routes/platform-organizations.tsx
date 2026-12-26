import { useState } from "react";

import { AppHeader } from "@/components/app-header";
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
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
  const [filter, setFilter] = useState<string>(ALL);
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
    body = (
      <p role="status" aria-live="polite">
        Loading organizations...
      </p>
    );
  } else if (list.isError && isForbidden(list.error)) {
    body = (
      <Alert role="alert" data-testid="permission-denied">
        <AlertTitle>Permission denied</AlertTitle>
        <AlertDescription>Only Platform Administrators can review organizations.</AlertDescription>
      </Alert>
    );
  } else if (list.isError) {
    body = (
      <Alert variant="destructive">
        <AlertTitle>Could not load organizations</AlertTitle>
        <AlertDescription>
          <p>Check your connection and try again.</p>
          <Button type="button" variant="outline" size="sm" onClick={() => void list.refetch()}>
            Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else if (list.data.items.length === 0) {
    body = (
      <p data-testid="empty-state" className="text-sm text-neutral-600">
        {filter === ALL
          ? "No organizations have applied yet."
          : `No ${STATUS_LABEL[filter as OrganizationStatus].toLowerCase()} organizations.`}
      </p>
    );
  } else {
    body = (
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Organizations</caption>
          <thead>
            <tr className="border-b">
              <th scope="col" className="py-2 pr-4 font-medium">
                Name
              </th>
              <th scope="col" className="py-2 pr-4 font-medium">
                Category
              </th>
              <th scope="col" className="py-2 pr-4 font-medium">
                Status
              </th>
              <th scope="col" className="py-2 pr-4 font-medium">
                Applied
              </th>
              <th scope="col" className="py-2 font-medium">
                Decisions
              </th>
            </tr>
          </thead>
          <tbody>
            {list.data.items.map((organization) => (
              <tr key={organization.id} className="border-b align-top">
                <th scope="row" className="py-2 pr-4 font-medium">
                  {organization.name}
                  <span className="block text-xs font-normal text-neutral-600">
                    {organization.slug}
                  </span>
                </th>
                <td className="py-2 pr-4">{organization.category_label}</td>
                <td className="py-2 pr-4">
                  {STATUS_LABEL[organization.status]}
                  {organization.status_reason ? (
                    <span className="block text-xs text-neutral-600">
                      {organization.status_reason}
                    </span>
                  ) : null}
                </td>
                <td className="py-2 pr-4">{formatDate(organization.created_at)}</td>
                <td className="py-2">
                  <div className="flex flex-wrap gap-2">
                    {allowedDecisions(organization.status).map((decision) => (
                      <Button
                        key={decision}
                        type="button"
                        size="sm"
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
    <>
      <AppHeader />
      <main className="mx-auto w-full max-w-4xl p-4 sm:p-8">
        <div className="grid gap-4">
          <h1 className="text-2xl font-semibold">Organization review</h1>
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
      </main>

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
    </>
  );
}
