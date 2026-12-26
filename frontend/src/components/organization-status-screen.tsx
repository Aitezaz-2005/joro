import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import type { OrganizationStatus } from "@/lib/org/transitions";

export const STATUS_LABELS: Readonly<Record<OrganizationStatus, string>> = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  suspended: "Suspended",
};

const STATUS_COPY: Readonly<
  Record<Exclude<OrganizationStatus, "approved">, { title: string; body: string }>
> = {
  pending: {
    title: "Application under review",
    body: "A platform administrator is reviewing this organization. You will be able to use it once it is approved.",
  },
  rejected: {
    title: "Application rejected",
    body: "This organization was not approved, so its workspace is not available.",
  },
  suspended: {
    title: "Organization suspended",
    body: "This organization is suspended. Its data is kept, and access returns if it is reinstated.",
  },
};

type Props = {
  status: Exclude<OrganizationStatus, "approved">;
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
      className="mx-auto flex w-full max-w-xl flex-col gap-4 px-4 py-8"
      aria-labelledby="org-status-heading"
    >
      {organizationName ? (
        <h1 id="org-status-heading" className="text-xl font-semibold break-words">
          {organizationName}
        </h1>
      ) : (
        <h1 id="org-status-heading" className="text-xl font-semibold">
          Organization
        </h1>
      )}
      <Alert>
        <AlertTitle>{copy.title}</AlertTitle>
        <AlertDescription>
          <p>{copy.body}</p>
          {trimmedReason !== "" ? (
            <p data-testid="status-reason" className="break-words">
              <span className="font-medium">Reason: </span>
              {trimmedReason}
            </p>
          ) : null}
        </AlertDescription>
      </Alert>
    </section>
  );
}
