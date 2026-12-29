import * as fc from "fast-check";
import { describe, it } from "vitest";
import { filterEvents, type ExploreEvent } from "./explore-filter";

const eventArb: fc.Arbitrary<ExploreEvent> = fc.record({
  id: fc.uuid(),
  slug: fc.constant("s"),
  organizationName: fc.string({ maxLength: 12 }),
  title: fc.string({ maxLength: 12 }),
  description: fc.constant(""),
  location: fc.constant(""),
  city: fc.constantFrom("Lahore", "Karachi", "Islamabad"),
  category: fc.constantFrom("Arts", "Technology", "Community"),
  startsAt: fc.constant("2030-01-01T10:00:00.000Z"),
  endsAt: fc.constant("2030-01-01T12:00:00.000Z"),
  capacity: fc.constant(null),
  registered: fc.constant(0),
  status: fc.constantFrom("open", "full", "closed"),
});

const filtersArb = fc.record({
  q: fc.string({ maxLength: 3 }),
  city: fc.constantFrom("", "Lahore", "Karachi", "Islamabad"),
  category: fc.constantFrom("", "Arts", "Technology", "Community"),
});

// Feature: 08-frontend-first, Property 1: Explore filter returns exactly the matching events
// Validates: Requirements 2.2, 2.3
describe("filterEvents", () => {
  it("returns exactly the matching events in the original order", () => {
    fc.assert(
      fc.property(fc.array(eventArb, { maxLength: 20 }), filtersArb, (events, filters) => {
        const needle = filters.q.toLowerCase();
        const expected = events.filter(
          (e) =>
            (e.title.toLowerCase().includes(needle) ||
              e.organizationName.toLowerCase().includes(needle)) &&
            (filters.city === "" || e.city === filters.city) &&
            (filters.category === "" || e.category === filters.category),
        );
        const actual = filterEvents(events, filters);
        return actual.length === expected.length && actual.every((e, i) => e === expected[i]);
      }),
      { numRuns: 200 },
    );
  });
});
