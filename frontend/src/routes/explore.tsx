import { SearchX } from "lucide-react";
import { useMemo, useState } from "react";
import { DemoBadge } from "@/components/demo-badge";
import { EventCard } from "@/components/event-card";
import { PublicLayout } from "@/components/public-layout";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { fieldClasses, Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { isDemoUnavailable, useExploreEvents } from "@/lib/data/demo-source";
import { filterEvents } from "@/lib/events/explore-filter";
import { cn } from "@/lib/utils";

function unique(values: string[]): string[] {
  return [...new Set(values)].sort((a, b) => a.localeCompare(b));
}

export function ExploreRoute() {
  const query = useExploreEvents();
  const [q, setQ] = useState("");
  const [city, setCity] = useState("");
  const [category, setCategory] = useState("");

  const events = query.data;
  const cities = useMemo(() => unique((events ?? []).map((event) => event.city)), [events]);
  const categories = useMemo(() => unique((events ?? []).map((event) => event.category)), [events]);
  const shown = useMemo(
    () => filterEvents(events ?? [], { q, city, category }),
    [events, q, city, category],
  );

  function clearFilters() {
    setQ("");
    setCity("");
    setCategory("");
  }

  let body;
  if (query.isPending) {
    body = <LoadingState label="Loading events..." />;
  } else if (query.isError && isDemoUnavailable(query.error)) {
    body = (
      <EmptyState
        testId="explore-unavailable"
        title="Event search is not available yet"
        description="Open a organization page or an event link you were given to register."
      />
    );
  } else if (query.isError) {
    body = (
      <ErrorState
        testId="explore-error"
        title="Could not load events"
        onRetry={() => void query.refetch()}
      />
    );
  } else if (query.data.length === 0) {
    body = (
      <EmptyState testId="explore-empty" title="No events yet" description="Check back soon." />
    );
  } else if (shown.length === 0) {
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
  } else {
    body = (
      <ul aria-label="Events" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((event) => (
          <EventCard key={`${event.slug}-${event.id}`} event={event} heading="h3" />
        ))}
      </ul>
    );
  }

  const ready = query.isSuccess && query.data.length > 0;
  return (
    <PublicLayout width="max-w-none" className="px-0 py-0 sm:px-0 sm:py-0">
      <section
        aria-labelledby="explore-heading"
        className="bg-grid border-b border-outline-variant px-4 pt-10 pb-10 sm:px-6 sm:pt-14"
      >
        <div className="mx-auto grid w-full max-w-3xl justify-items-center gap-4 text-center">
          {query.isSuccess ? <DemoBadge /> : null}
          <h1
            id="explore-heading"
            className="text-display-lg-mobile text-on-surface sm:text-display-lg"
          >
            Explore events
          </h1>
          <p className="max-w-xl text-body-lg text-on-surface-variant">
            Find an event near you and get a ticket in a minute. No password needed.
          </p>
          {ready ? (
            <form
              role="search"
              aria-label="Filter events"
              className="grid w-full gap-3 rounded-lg border border-outline-variant bg-surface p-3 text-left shadow-card sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]"
              onSubmit={(event) => event.preventDefault()}
            >
              <div className="grid gap-1.5">
                <Label htmlFor="explore-q">Search</Label>
                <Input
                  id="explore-q"
                  type="search"
                  value={q}
                  placeholder="Event or organization name"
                  onChange={(event) => setQ(event.target.value)}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="explore-city">City</Label>
                <select
                  id="explore-city"
                  value={city}
                  onChange={(event) => setCity(event.target.value)}
                  className={cn(fieldClasses, "h-11 px-3")}
                >
                  <option value="">All cities</option>
                  {cities.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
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
                  {categories.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </div>
            </form>
          ) : null}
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
          {ready ? (
            <p className="text-body-md text-on-surface-variant" aria-live="polite">
              Showing {shown.length} of {query.data.length} events
            </p>
          ) : null}
        </div>
        {body}
      </section>
    </PublicLayout>
  );
}
