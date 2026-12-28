import { cn } from "@/lib/utils";

/** Copyright line. It links nowhere, because no terms, privacy, or help pages exist yet. */
export function SiteFooter({ className }: { className?: string }) {
  const year = new Date().getFullYear();
  return (
    <footer
      className={cn(
        "border-t border-outline-variant bg-surface-container-low px-4 py-4 text-label-sm text-on-surface-variant",
        className,
      )}
    >
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <p>© {year} Joro</p>
        <p>Community operations for organizations.</p>
      </div>
    </footer>
  );
}
