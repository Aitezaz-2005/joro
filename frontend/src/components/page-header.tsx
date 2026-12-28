import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export interface PageHeaderProps {
  title: ReactNode;
  description?: ReactNode;
  /** Small line above the title, for example a status badge. */
  eyebrow?: ReactNode;
  /** Buttons or links aligned to the right on wide screens. */
  actions?: ReactNode;
  titleId?: string;
  className?: string;
}

/** Page title block of the signed-in screens (the dashboard export's heading). */
export function PageHeader({
  title,
  description,
  eyebrow,
  actions,
  titleId,
  className,
}: PageHeaderProps) {
  return (
    <div
      className={cn("flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", className)}
    >
      <div className="grid min-w-0 gap-1">
        {eyebrow ? <div className="flex flex-wrap items-center gap-2">{eyebrow}</div> : null}
        <h1
          id={titleId}
          className="text-headline-lg break-words text-on-surface sm:text-[32px] sm:leading-10"
        >
          {title}
        </h1>
        {description ? (
          <p className="max-w-2xl text-body-lg text-on-surface-variant">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}
