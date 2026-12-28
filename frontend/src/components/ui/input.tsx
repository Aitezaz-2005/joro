import * as React from "react";

import { cn } from "@/lib/utils";

/** Shared field look for Input, Textarea, and the Select trigger (Requirement 3.2). */
export const fieldClasses = cn(
  "w-full min-w-0 rounded-md border border-outline-variant bg-surface text-body-lg text-on-surface shadow-xs md:text-body-md",
  "transition-[color,box-shadow,border-color] duration-state-change ease-state-change outline-none",
  "placeholder:text-on-surface-variant/70",
  "focus-visible:border-primary focus-visible:ring-[3px] focus-visible:ring-ring/25",
  "aria-invalid:border-error aria-invalid:ring-[3px] aria-invalid:ring-error/15",
  "disabled:cursor-not-allowed disabled:bg-surface-container-low disabled:opacity-60",
);

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        fieldClasses,
        "h-11 px-4 py-2",
        "file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-label-lg file:text-on-surface",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
