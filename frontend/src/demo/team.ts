export type TeamRole = "owner" | "manager" | "check_in_staff";

export const TEAM_ROLES: readonly { value: TeamRole; label: string }[] = [
  { value: "owner", label: "Owner" },
  { value: "manager", label: "Manager" },
  { value: "check_in_staff", label: "Check-in Staff" },
];

export type TeamEntry = {
  id: string;
  name: string;
  email: string;
  role: TeamRole;
  status: "active" | "pending";
};

const entries: TeamEntry[] = [
  {
    id: "demo-team-1",
    name: "Amina Khan",
    email: "amina@example.org",
    role: "owner",
    status: "active",
  },
  {
    id: "demo-team-2",
    name: "Bilal Ahmed",
    email: "bilal@example.org",
    role: "manager",
    status: "active",
  },
  {
    id: "demo-team-3",
    name: "Sara Malik",
    email: "sara@example.org",
    role: "check_in_staff",
    status: "active",
  },
];

export function listTeam(): TeamEntry[] {
  return entries.map((entry) => ({ ...entry }));
}

/** Adds a pending invitation. The role must be one of the three fixed roles. */
export function inviteMember(email: string, role: TeamRole): TeamEntry {
  if (!TEAM_ROLES.some((item) => item.value === role)) throw new Error("Unknown role.");
  const entry: TeamEntry = {
    id: `demo-team-${entries.length + 1}`,
    name: email,
    email,
    role,
    status: "pending",
  };
  entries.push(entry);
  return { ...entry };
}
