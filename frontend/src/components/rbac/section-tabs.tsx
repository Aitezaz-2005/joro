import { Link } from "react-router";

import { cn } from "@/lib/utils";

export interface SectionTab {
  key: string;
  label: string;
  to: string;
}

/** Link navigation between member sections. Wraps at narrow widths. */
export function SectionTabs({
  tabs,
  activeKey,
  label = "Members sections",
  className,
}: {
  tabs: readonly SectionTab[];
  activeKey: string;
  label?: string;
  className?: string;
}) {
  return (
    <nav aria-label={label} className={className}>
      <ul className="flex flex-wrap gap-2 border-b border-outline-variant pb-2">
        {tabs.map((tab) => {
          const active = tab.key === activeKey;
          return (
            <li key={tab.key}>
              <Link
                to={tab.to}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "inline-flex min-h-10 min-w-10 items-center rounded-md px-4 text-label-lg outline-none",
                  "focus-visible:ring-[3px] focus-visible:ring-ring/40",
                  active
                    ? "bg-primary-container text-on-primary-container"
                    : "text-on-surface-variant hover:bg-surface-container",
                )}
              >
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
