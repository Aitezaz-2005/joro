import * as React from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export type PasswordFieldProps = Omit<React.ComponentProps<"input">, "type">;

/** Password input with a reveal/hide toggle. The input is hidden by default. */
export const PasswordField = React.forwardRef<HTMLInputElement, PasswordFieldProps>(
  ({ className, ...props }, ref) => {
    const [visible, setVisible] = React.useState(false);
    return (
      <div className="relative">
        <Input
          {...props}
          ref={ref}
          type={visible ? "text" : "password"}
          className={className ? `pr-11 ${className}` : "pr-11"}
        />
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="absolute right-0 top-0 h-full px-3"
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          disabled={props.disabled}
          onClick={() => setVisible((v) => !v)}
        >
          {visible ? "Hide" : "Show"}
        </Button>
      </div>
    );
  },
);
PasswordField.displayName = "PasswordField";
