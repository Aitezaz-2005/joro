import type { ExploreEvent } from "@/lib/events/explore-filter";

const DAY = 24 * 60 * 60 * 1000;

function at(daysFromNow: number, hour: number, lengthHours: number) {
  const start = new Date(Date.now() + daysFromNow * DAY);
  start.setUTCHours(hour, 0, 0, 0);
  const end = new Date(start.getTime() + lengthHours * 60 * 60 * 1000);
  return { startsAt: start.toISOString(), endsAt: end.toISOString() };
}

/** Fixed sample events. University names are demo seed data only. */
export const DEMO_EVENTS: readonly ExploreEvent[] = [
  {
    id: "demo-event-1",
    slug: "demo-robotics-society",
    organizationName: "Robotics Society",
    title: "Robot Build Night",
    description: "Bring a laptop and build a line-following robot with the team.",
    location: "Engineering Block, Room 12",
    city: "Lahore",
    category: "Technology",
    ...at(5, 15, 3),
    capacity: 40,
    registered: 22,
    status: "open",
  },
  {
    id: "demo-event-2",
    slug: "demo-debating-club",
    organizationName: "Debating Society",
    title: "Inter-Department Debate Final",
    description: "The final round of the annual debate league. Everyone is welcome.",
    location: "Main Auditorium",
    city: "Islamabad",
    category: "Arts",
    ...at(9, 13, 2),
    capacity: 100,
    registered: 100,
    status: "full",
  },
  {
    id: "demo-event-3",
    slug: "demo-robotics-society",
    organizationName: "Robotics Society",
    title: "Intro to Microcontrollers",
    description: "A beginner workshop with free kits for the first twenty people.",
    location: "Electronics Lab",
    city: "Lahore",
    category: "Technology",
    ...at(14, 10, 4),
    capacity: 20,
    registered: 4,
    status: "open",
  },
  {
    id: "demo-event-4",
    slug: "demo-green-campus",
    organizationName: "Green Campus",
    title: "Tree Planting Drive",
    description: "Plant saplings around the campus. Gloves and water are provided.",
    location: "North Lawn",
    city: "Karachi",
    category: "Community",
    ...at(3, 8, 3),
    capacity: null,
    registered: 57,
    status: "open",
  },
  {
    id: "demo-event-5",
    slug: "demo-film-circle",
    organizationName: "Film Circle",
    title: "Short Film Screening",
    description: "Student short films followed by a talk with the directors.",
    location: "Media Hall",
    city: "Karachi",
    category: "Arts",
    ...at(-2, 18, 2),
    capacity: 60,
    registered: 41,
    status: "closed",
  },
];

export function listExploreEvents(): ExploreEvent[] {
  return DEMO_EVENTS.map((event) => ({ ...event }));
}

export function findExploreEvent(slug: string, eventId: string): ExploreEvent | null {
  return DEMO_EVENTS.find((event) => event.slug === slug && event.id === eventId) ?? null;
}

export function listOrganizationEvents(slug: string): ExploreEvent[] {
  return DEMO_EVENTS.filter((event) => event.slug === slug).map((event) => ({ ...event }));
}
