import { Link } from "react-router";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { OrganizationStatus } from "@/lib/org/transitions";

export const STATUS_LABELS: Readonly<Record<OrganizationStatus, string>> = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  suspended: "Suspended",
};

type NotOperational = Exclude<OrganizationStatus, "approved">;

const STATUS_COPY: Readonly<
  Record<
    NotOperational,
    { title: string; body: string; variant: "info" | "destructive" | "warning" }
  >
> = {
  pending: {
    title: "Application under review",
    body: "A platform administrator is reviewing this organization. You will be able to use it once it is approved.",
    variant: "info",
  },
  rejected: {
    title: "Application rejected",
    body: "This organization was not approved, so its workspace is not available.",
    variant: "destructive",
  },
  suspended: {
    title: "Organization suspended",
    body: "This organization is suspended. Its data is kept, and access returns if it is reinstated.",
    variant: "warning",
  },
};

type Props = {
  status: NotOperational;
  organizationName?: string;
  /** Shown only when a non-empty reason exists. Rendered as plain text. */
  reason?: string | null;
};

/** Explains why an organization workspace is not operational. */
export function OrganizationStatusScreen({ status, organizationName, reason }: Props) {
  const copy = STATUS_COPY[status];
  const trimmedReason = reason?.trim() ?? "";
  return (
    <section
      className="mx-auto grid w-full max-w-xl gap-4 rounded-lg border border-outline-variant bg-surface p-6 shadow-card sm:p-8"
      aria-labelledby="org-status-heading"
    >
      <p className="text-label-md tracking-wide text-primary uppercase">Organization status</p>
      <h1 id="org-status-heading" className="text-headline-lg break-words">
        {organizationName ? organizationName : "Organization"}
      </h1>
      <Alert variant={copy.variant}>
        <AlertTitle>{copy.title}</AlertTitle>
        <AlertDescription>
          <p>{copy.body}</p>
          {trimmedReason !== "" ? (
            <p data-testid="status-reason" className="break-words whitespace-pre-wrap">
              <span className="font-semibold">Reason: </span>
              {trimmedReason}
            </p>
          ) : null}
        </AlertDescription>
      </Alert>
      <div>
        <Button asChild variant="outline" className="w-full sm:w-auto">
          <Link to="/organizations">Back to organizations</Link>
        </Button>
      </div>
    </section>
  );
}
