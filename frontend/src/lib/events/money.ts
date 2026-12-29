/**
 * Money helpers for event ticket prices. Amounts are integer minor units
 * (1 PKR = 100 minor units). Parsing and formatting work on strings only,
 * so no floating point arithmetic touches a price.
 */

const PKR_PATTERN = /^(\d{1,3}(?:,\d{3})+|\d+)?(?:\.(\d{1,2}))?$/;

/**
 * Parse a PKR amount typed by a user into integer minor units.
 * Accepts digits with optional thousands commas and up to two decimals.
 * Returns null for empty, negative, malformed, or unsafe-sized input.
 */
export function parsePkrToMinor(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "" || trimmed === ".") return null;
  const match = PKR_PATTERN.exec(trimmed);
  if (!match) return null;
  const whole = (match[1] ?? "0").replaceAll(",", "");
  const fraction = (match[2] ?? "").padEnd(2, "0");
  const minor = Number(`${whole}${fraction}`);
  return Number.isSafeInteger(minor) ? minor : null;
}

/** Plain editable text for a minor-unit amount, e.g. 150050 -> "1500.50", 150000 -> "1500". */
export function minorToPkrInput(minor: number): string {
  const { whole, fraction } = split(minor);
  return fraction === "00" ? whole : `${whole}.${fraction}`;
}

/** Display text such as "PKR 1,500.00". Always two decimals. */
export function formatMinor(minor: number, currency = "PKR"): string {
  const { whole, fraction } = split(minor);
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${currency} ${grouped}.${fraction}`;
}

function split(minor: number): { whole: string; fraction: string } {
  if (!Number.isSafeInteger(minor) || minor < 0) {
    throw new RangeError("Minor units must be a non-negative safe integer");
  }
  const digits = String(minor).padStart(3, "0");
  return { whole: digits.slice(0, -2), fraction: digits.slice(-2) };
}
