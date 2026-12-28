import { Infinity as InfinityIcon } from "lucide-react";
import { Link } from "react-router";

import { cn } from "@/lib/utils";

/** Logo square and "Joro" wordmark, linking home. */
export function BrandMark({ to = "/", className }: { to?: string; className?: string }) {
  return (
    <Link
      to={to}
      aria-label="Joro home"
      className={cn(
        "inline-flex min-h-10 items-center gap-2.5 rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className="inline-flex size-8 items-center justify-center rounded-sm bg-primary text-on-primary shadow-sm"
      >
        <InfinityIcon className="size-5" strokeWidth={2.25} />
      </span>
      <span className="font-display text-headline-md font-semibold tracking-tight text-on-surface">
        Joro
      </span>
    </Link>
  );
}
