export type DashboardNumber = { key: string; label: string; value: number };

/** At most four numbers. No finance or announcement tiles. */
export function dashboardNumbers(): DashboardNumber[] {
  return [
    { key: "events", label: "Upcoming events", value: 3 },
    { key: "registrations", label: "Registrations", value: 86 },
    { key: "checkedIn", label: "Checked in", value: 41 },
    { key: "team", label: "Team members", value: 4 },
  ];
}
