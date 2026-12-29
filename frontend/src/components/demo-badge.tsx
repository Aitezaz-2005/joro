import { StatusBadge } from "@/components/status-badge";

/** Marks a screen that reads from the demo data layer. */
export function DemoBadge({ className }: { className?: string }) {
  return (
    <StatusBadge tone="warning" className={className}>
      Demo data
    </StatusBadge>
  );
}
