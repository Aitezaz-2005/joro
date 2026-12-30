import { useInfiniteQuery } from "@tanstack/react-query";
import { SearchX } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { DemoBadge } from "@/components/demo-badge";
import { EventCard } from "@/components/event-card";
import { PublicLayout } from "@/components/public-layout";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { fieldClasses, Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { searchEventStatus, searchPublicEvents, type PublicSearchEvent } from "@/lib/api/guest";
import { loadDemo } from "@/lib/data/demo-source";
import { filterEvents, type ExploreEvent } from "@/lib/events/explore-filter";
import { cn } from "@/lib/utils";

/** The fixed organization categories (seed data of the organizations migration). */
export const EXPLORE_CATEGORIES: readonly { code: string; label: string }[] = [
  { code: "arts", label: "Arts and culture" },
  { code: "sports", label: "Sports and recreation" },
  { code: "volunteer", label: "Volunteer and service" },
  { code: "professional", label: "Professional and academic" },
  { code: "community", label: "Community" },
  { code: "other", label: "Other" },
];

const PAGE_SIZE = 12;

function toExploreEvent(event: PublicSearchEvent): ExploreEvent {
  return {
    id: event.id,
    slug: event.organization_slug,
    organizationName: event.organization_name,
    title: event.title,
    description: event.description,
    location: event.location ?? (event.format === "online" ? "Online" : ""),
    city: "",
    category: event.category_label,
    startsAt: event.starts_at,
    endsAt: event.ends_at,
    capacity: null,
    registered: 0,
    status: searchEventStatus(event),
  };
}

type ExplorePage = { items: ExploreEvent[]; nextCursor: string | null; isDemo: boolean };

function useDebounced(value: string, ms = 300): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

/** The real search first. Only when it fails and the demo flag is on, the demo events. */
function useExplore(q: string, category: string) {
  return useInfiniteQuery({
    queryKey: ["public", "events", "explore", { q, category }],
    initialPageParam: undefined as string | undefined,
    retry: false,
    queryFn: async ({ pageParam, signal }): Promise<ExplorePage> => {
      try {
        const page = await searchPublicEvents(
          { q, category: category || undefined, cursor: pageParam, limit: PAGE_SIZE },
          signal,
        );
        return {
          items: page.items.map(toExploreEvent),
          nextCursor: page.next_cursor,
          isDemo: false,
        };
      } catch (error) {
        try {
          const label = EXPLORE_CATEGORIES.find((c) => c.code === category)?.label ?? "";
          const demo = filterEvents((await loadDemo()).listExploreEvents(), { q }).filter(
            (event) => label === "" || event.category === label,
          );
          return { items: demo, nextCursor: null, isDemo: true };
        } catch {
          // Demo unavailable: report the real error.
        }
        throw error;
      }
    },
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });
}

export function ExploreRoute() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const debouncedQ = useDebounced(q);
  const query = useExplore(debouncedQ.trim(), category);

  const events = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data]);
  const isDemo = query.data?.pages.some((page) => page.isDemo) === true;
  const filtering = debouncedQ.trim() !== "" || category !== "";

  function clearFilters() {
    setQ("");
    setCategory("");
  }

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading events..." />;
  } else if (query.isError) {
    body = (
      <ErrorState
        testId="explore-error"
        title="Could not load events"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (events.length === 0 && filtering) {
    body = (
      <EmptyState
        testId="explore-no-match"
        icon={SearchX}
        title="No events match"
        description="Try a different search or remove a filter."
        action={
          <Button type="button" variant="outline" className="min-h-10" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      />
    );
  } else if (events.length === 0) {
    body = (
      <EmptyState testId="explore-empty" title="No events yet" description="Check back soon." />
    );
  } else {
    body = (
      <div className="grid gap-4">
        <ul aria-label="Events" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((event) => (
            <EventCard key={`${event.slug}-${event.id}`} event={event} heading="h3" />
          ))}
        </ul>
        {query.hasNextPage ? (
          <Button
            type="button"
            variant="outline"
            className="min-h-11 w-full justify-self-center sm:w-auto"
            disabled={query.isFetchingNextPage}
            onClick={() => void query.fetchNextPage()}
          >
            {query.isFetchingNextPage ? "Loading..." : "Show more events"}
          </Button>
        ) : null}
      </div>
    );
  }

  return (
    <PublicLayout width="max-w-none" className="px-0 py-0 sm:px-0 sm:py-0">
      <section
        aria-labelledby="explore-heading"
        className="bg-grid border-b border-outline-variant px-4 pt-10 pb-10 sm:px-6 sm:pt-14"
      >
        <div className="mx-auto grid w-full max-w-3xl justify-items-center gap-4 text-center">
          {isDemo ? <DemoBadge /> : null}
          <h1
            id="explore-heading"
            className="text-display-lg-mobile text-on-surface sm:text-display-lg"
          >
            Explore events
          </h1>
          <p className="max-w-xl text-body-lg text-on-surface-variant">
            Find an event near you and get a ticket in a minute. No password needed.
          </p>
          <form
            role="search"
            aria-label="Filter events"
            className="grid w-full gap-3 rounded-lg border border-outline-variant bg-surface p-3 text-left shadow-card sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]"
            onSubmit={(event) => event.preventDefault()}
          >
            <div className="grid gap-1.5">
              <Label htmlFor="explore-q">Search</Label>
              <Input
                id="explore-q"
                type="search"
                value={q}
                maxLength={100}
                placeholder="Event or organization name"
                onChange={(event) => setQ(event.target.value)}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="explore-category">Category</Label>
              <select
                id="explore-category"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
                className={cn(fieldClasses, "h-11 px-3")}
              >
                <option value="">All categories</option>
                {EXPLORE_CATEGORIES.map((item) => (
                  <option key={item.code} value={item.code}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
          </form>
        </div>
      </section>
      <section
        aria-labelledby="explore-results"
        className="mx-auto grid w-full max-w-5xl gap-4 px-4 py-8 sm:px-6"
      >
        <div className="grid gap-1 border-b border-outline-variant pb-3">
          <h2 id="explore-results" className="text-headline-md text-on-surface">
            Upcoming events
          </h2>
          {query.isSuccess && events.length > 0 ? (
            <p className="text-body-md text-on-surface-variant" aria-live="polite">
              Showing {events.length} {events.length === 1 ? "event" : "events"}
              {query.hasNextPage ? ", more available" : ""}
            </p>
          ) : null}
        </div>
        {body}
      </section>
    </PublicLayout>
  );
}
