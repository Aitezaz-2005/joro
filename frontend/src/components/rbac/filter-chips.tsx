import { cn } from "@/lib/utils";

export interface FilterChipOption<T extends string> {
  value: T;
  label: string;
}

/** Single-select group of toggle buttons. */
export function FilterChips<T extends string>({
  options,
  value,
  onChange,
  label,
  className,
}: {
  options: readonly FilterChipOption<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  className?: string;
}) {
  return (
    <div role="group" aria-label={label} className={cn("flex flex-wrap gap-2", className)}>
      {options.map((option) => {
        const pressed = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={pressed}
            onClick={() => onChange(option.value)}
            className={cn(
              "inline-flex min-h-10 min-w-10 items-center justify-center rounded-full border px-4 text-label-lg outline-none",
              "focus-visible:ring-[3px] focus-visible:ring-ring/40",
              pressed
                ? "border-primary bg-primary-container text-on-primary-container"
                : "border-outline-variant bg-surface text-on-surface hover:bg-surface-container-low",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
