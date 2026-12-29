/** True only when `VITE_USE_DEMO_DATA` is the string "true". Read at call time so tests can stub it. */
export function isDemoEnabled(): boolean {
  return import.meta.env.VITE_USE_DEMO_DATA === "true";
}
