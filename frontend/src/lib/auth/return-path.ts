const UNSAFE_CHARACTER = /[\\\p{Cc}]/u;

/**
 * Returns `raw` only when it is a same-origin path: one leading "/", not "//" or "/\",
 * no scheme, no backslash or control character anywhere. Otherwise returns `fallback`.
 */
export function safeReturnPath(raw: unknown, fallback: string): string {
  if (typeof raw !== "string") return fallback;
  if (!raw.startsWith("/") || raw.startsWith("//")) return fallback;
  if (UNSAFE_CHARACTER.test(raw)) return fallback;
  try {
    const parsed = new URL(raw, "http://local.invalid");
    if (parsed.origin !== "http://local.invalid") return fallback;
  } catch {
    return fallback;
  }
  return raw;
}
