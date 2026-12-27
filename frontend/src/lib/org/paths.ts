/**
 * Builds `/organizations/{id}` plus an optional suffix. This is the only helper that
 * interpolates an organization ID, so the ID only ever travels as a path segment.
 */
export function orgPath(organizationId: string, suffix = ""): string {
  const base = `/organizations/${encodeURIComponent(organizationId)}`;
  if (suffix === "") return base;
  return suffix.startsWith("/") ? `${base}${suffix}` : `${base}/${suffix}`;
}
