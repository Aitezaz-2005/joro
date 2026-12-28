import { useId } from "react";

import { StatusBadge } from "@/components/status-badge";
import { cn } from "@/lib/utils";

export interface CatalogPermission {
  code: string;
  area: string;
  description: string;
  is_enforced: boolean;
}

/** Grouped checkboxes. Codes the caller lacks are disabled with visible text (a hint only). */
export function PermissionChecklist({
  permissions,
  selected,
  onChange,
  callerCodes,
  disabled = false,
  className,
}: {
  permissions: readonly CatalogPermission[];
  selected: readonly string[];
  onChange: (codes: string[]) => void;
  /** Codes the caller holds. Others cannot be granted. */
  callerCodes: ReadonlySet<string>;
  disabled?: boolean;
  className?: string;
}) {
  const baseId = useId();
  const areas = new Map<string, CatalogPermission[]>();
  for (const permission of permissions) {
    const group = areas.get(permission.area) ?? [];
    group.push(permission);
    areas.set(permission.area, group);
  }

  function toggle(code: string, checked: boolean) {
    const next = checked
      ? [...selected.filter((c) => c !== code), code]
      : selected.filter((c) => c !== code);
    onChange(next);
  }

  return (
    <div className={cn("grid gap-4", className)}>
      {[...areas.entries()].map(([area, items]) => (
        <fieldset key={area} className="grid gap-2 rounded-lg border border-outline-variant p-3">
          <legend className="px-1 text-label-lg text-on-surface capitalize">{area}</legend>
          {items.map((permission) => {
            const id = `${baseId}-${permission.code}`;
            const lacks = !callerCodes.has(permission.code);
            const isDisabled = disabled || lacks;
            return (
              <div key={permission.code} className="flex items-start gap-3">
                <label
                  htmlFor={id}
                  className="flex min-h-10 min-w-10 shrink-0 cursor-pointer items-center justify-center"
                >
                  <span className="sr-only">{permission.code}</span>
                  <input
                    id={id}
                    type="checkbox"
                    className="size-5 accent-primary"
                    checked={selected.includes(permission.code)}
                    disabled={isDisabled}
                    aria-describedby={`${id}-desc`}
                    onChange={(event) => toggle(permission.code, event.target.checked)}
                  />
                </label>
                <div id={`${id}-desc`} className="min-w-0 py-2">
                  <p className="text-body-md break-words text-on-surface">
                    <span className="font-medium">{permission.code}</span>
                    {": "}
                    {permission.description}
                  </p>
                  <div className="mt-1 flex flex-wrap gap-2">
                    {permission.is_enforced ? null : (
                      <StatusBadge tone="info">Not enforced yet</StatusBadge>
                    )}
                    {lacks ? (
                      <span className="text-body-sm text-on-surface-variant">
                        You do not hold this permission, so you cannot grant it.
                      </span>
                    ) : null}
                  </div>
                </div>
              </div>
            );
          })}
        </fieldset>
      ))}
    </div>
  );
}
