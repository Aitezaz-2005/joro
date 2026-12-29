/**
 * Builds `/organizations/{id}` plus an optional suffix. This is the only helper that
 * interpolates an organization ID, so the ID only ever travels as a path segment.
 */
export function orgPath(organizationId: string, suffix = ""): string {
  const base = `/organizations/${encodeURIComponent(organizationId)}`;
  if (suffix === "") return base;
  return suffix.startsWith("/") ? `${base}${suffix}` : `${base}/${suffix}`;
}

export const MY_TICKETS_PATH = "/my-tickets";

function eventSegment(eventId: string): string {
  return `events/${encodeURIComponent(eventId)}`;
}

export function eventsPath(organizationId: string): string {
  return orgPath(organizationId, "events");
}

export function eventNewPath(organizationId: string): string {
  return orgPath(organizationId, "events/new");
}

export function eventPath(organizationId: string, eventId: string): string {
  return orgPath(organizationId, eventSegment(eventId));
}

export function eventEditPath(organizationId: string, eventId: string): string {
  return orgPath(organizationId, `${eventSegment(eventId)}/edit`);
}

export function eventRegistrationsPath(organizationId: string, eventId: string): string {
  return orgPath(organizationId, `${eventSegment(eventId)}/registrations`);
}

export function eventAttendancePath(organizationId: string, eventId: string): string {
  return orgPath(organizationId, `${eventSegment(eventId)}/attendance`);
}

/** Public event page. Outside the signed-in area, so it uses the organization slug. */
export function publicEventPath(slug: string, eventId: string): string {
  return `/public/${encodeURIComponent(slug)}/events/${encodeURIComponent(eventId)}`;
}
