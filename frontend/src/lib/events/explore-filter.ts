export type ExploreEvent = {
  id: string;
  slug: string;
  organizationName: string;
  title: string;
  description: string;
  location: string;
  city: string;
  category: string;
  startsAt: string;
  endsAt: string;
  capacity: number | null;
  registered: number;
  status: "open" | "full" | "closed";
};

export type ExploreFilters = { q?: string; city?: string; category?: string };

/**
 * Events whose title or organization name contains `q` (ignoring case) and whose city and
 * category equal each selected filter. Empty or missing values select everything.
 * The original order is kept.
 */
export function filterEvents<T extends ExploreEvent>(
  events: readonly T[],
  { q = "", city = "", category = "" }: ExploreFilters,
): T[] {
  const needle = q.toLowerCase();
  return events.filter(
    (event) =>
      (needle === "" ||
        event.title.toLowerCase().includes(needle) ||
        event.organizationName.toLowerCase().includes(needle)) &&
      (city === "" || event.city === city) &&
      (category === "" || event.category === category),
  );
}
