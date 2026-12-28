import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export const DEVELOPMENT_SIMULATION_LABEL = "Development simulation: no email was sent";

/**
 * Shows a one-time invitation link with a copy button. The parent holds the link in
 * state only while the dialog is open and clears it on close, so it is never persisted.
 */
export function CopyOnceField({
  link,
  label = "Invitation link",
}: {
  link: string;
  label?: string;
}) {
  const id = useId();
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
  }

  return (
    <div className="grid gap-2">
      <p className="text-label-md text-on-surface-variant">{DEVELOPMENT_SIMULATION_LABEL}</p>
      <Label htmlFor={id}>{label}</Label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input id={id} readOnly value={link} onFocus={(event) => event.currentTarget.select()} />
        <Button type="button" variant="outline" onClick={() => void copy()}>
          Copy link
        </Button>
      </div>
      <p role="status" aria-live="polite" className="min-h-5 text-body-md text-on-surface-variant">
        {status === "copied" ? "Link copied." : ""}
      </p>
      {status === "failed" ? (
        <p role="alert" className="text-body-md text-error">
          Could not copy the link. Select it and copy it manually.
        </p>
      ) : null}
      <p className="text-body-md text-on-surface-variant">
        This link is shown once. It is not available after you close this dialog.
      </p>
    </div>
  );
}
