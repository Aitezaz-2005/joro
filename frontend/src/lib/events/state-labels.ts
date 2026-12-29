import type { BadgeTone } from "@/components/status-badge";

export type StoredEventState = "draft" | "published" | "cancelled" | "completed" | "archived";
export type RegistrationState =
  "registration_upcoming" | "registration_open" | "registration_closed";
export type TimingState = "ongoing" | "ended";
export type RegistrationStatus = "pending_payment" | "confirmed" | "cancelled" | "rejected";

export interface StateLabel {
  label: string;
  tone: BadgeTone;
}

export const STORED_STATE_LABELS: Record<StoredEventState, StateLabel> = {
  draft: { label: "Draft", tone: "neutral" },
  published: { label: "Published", tone: "success" },
  cancelled: { label: "Cancelled", tone: "error" },
  completed: { label: "Completed", tone: "info" },
  archived: { label: "Archived", tone: "neutral" },
};

export const REGISTRATION_STATE_LABELS: Record<RegistrationState, StateLabel> = {
  registration_upcoming: { label: "Registration opens soon", tone: "info" },
  registration_open: { label: "Registration open", tone: "success" },
  registration_closed: { label: "Registration closed", tone: "warning" },
};

export const TIMING_STATE_LABELS: Record<TimingState, StateLabel> = {
  ongoing: { label: "Ongoing", tone: "primary" },
  ended: { label: "Ended", tone: "neutral" },
};

export const REGISTRATION_STATUS_LABELS: Record<RegistrationStatus, StateLabel> = {
  pending_payment: { label: "Pending payment", tone: "warning" },
  confirmed: { label: "Confirmed", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  rejected: { label: "Rejected", tone: "error" },
};

/**
 * Pick the one label to show for an event: timing state wins while the event
 * runs or has ended, then the registration state, then the stored state.
 */
export function eventDisplayState(event: {
  status: StoredEventState;
  registration_state: RegistrationState | null;
  timing_state: TimingState | null;
}): StateLabel {
  if (event.status === "published") {
    if (event.timing_state) return TIMING_STATE_LABELS[event.timing_state];
    if (event.registration_state) return REGISTRATION_STATE_LABELS[event.registration_state];
  }
  return STORED_STATE_LABELS[event.status];
}
