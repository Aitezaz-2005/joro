import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

/** Matches the backend limit on the scan body token. */
export const MAX_TOKEN_LENGTH = 512;

export interface ManualCodeFormProps {
  onSubmit: (token: string) => void;
  pending?: boolean;
  disabled?: boolean;
}

/** Text field for a pasted ticket code. The value is cleared after submit and never stored. */
export function ManualCodeForm({
  onSubmit,
  pending = false,
  disabled = false,
}: ManualCodeFormProps) {
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const inputId = React.useId();
  const errorId = `${inputId}-error`;

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = value.trim();
    if (!token) {
      setError("Enter the ticket code.");
      return;
    }
    if (token.length > MAX_TOKEN_LENGTH) {
      setError("The ticket code is too long.");
      return;
    }
    setError(null);
    setValue("");
    onSubmit(token);
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-2">
      <Label htmlFor={inputId}>Ticket code</Label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Input
          id={inputId}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          disabled={disabled || pending}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
        />
        <Button type="submit" disabled={disabled || pending}>
          {pending ? "Checking..." : "Check in"}
        </Button>
      </div>
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-error">
          {error}
        </p>
      ) : null}
    </form>
  );
}
