import { describe, expect, it } from "vitest";

// organizations.ts and platform.ts belong to the organization-tenancy spec and use its routes.
// members.ts, roles.ts, invitations.ts, permissions.ts, and public.ts belong to 05-membership-rbac.
// events.ts belongs to 06-events-registration-attendance. guest.ts belongs to 09-core-flow-live.
const sources = import.meta.glob(
  [
    "./*.ts",
    "!./*.test.ts",
    "!./organizations.ts",
    "!./platform.ts",
    "!./members.ts",
    "!./roles.ts",
    "!./invitations.ts",
    "!./permissions.ts",
    "!./public.ts",
    "!./events.ts",
    "!./guest.ts",
  ],
  {
    query: "?raw",
    import: "default",
    eager: true,
  },
) as Record<string, string>;

/** Strips comments, and the authentication spec's own prefix and /me paths, which are not Product_Feature routes. */
function stripped(raw: string): string {
  return raw
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "")
    .replace(/"\/api\/v1"/g, '""');
}

describe("lib/api", () => {
  it("references no Product_Feature route", () => {
    const files = Object.keys(sources);
    expect(files.length).toBeGreaterThan(0);
    const forbidden = /\/api\/v1|\/(organizations|events|members|payments|tickets|documents)\b/;
    for (const [file, raw] of Object.entries(sources)) {
      expect(forbidden.test(stripped(raw)), `${file} references a product route`).toBe(false);
    }
  });

  it("only targets health and /me paths", () => {
    const paths = Object.values(sources).flatMap(
      (t) => stripped(t).match(/"\/[a-z][a-z/_-]*"/g) ?? [],
    );
    for (const p of paths) {
      expect(p.startsWith('"/health/') || p === '"/me"' || p === '"/me/deactivation-request"').toBe(
        true,
      );
    }
  });
});
