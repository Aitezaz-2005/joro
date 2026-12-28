import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import * as fc from "fast-check";
import { createElement, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { configureApiFetch } from "@/lib/api/client";
import { useOrganization, useUpdateOrganization } from "@/lib/api/organizations";
import { useDecideOrganization } from "@/lib/api/platform";
import {
  readStored,
  resolveCurrentOrganization,
  storageKey,
  writeStored,
} from "./current-organization";
import { orgPath } from "./paths";
import { RESERVED_SLUGS } from "./reserved-slugs";
import {
  decisionSchema,
  normalizeSlug,
  organizationApplicationSchema,
  settingsSchema,
  slugSchema,
} from "./schemas";

const fixtureText = Object.values(
  import.meta.glob("../../test/fixtures/slug-cases.json", {
    query: "?raw",
    import: "default",
    eager: true,
  }) as Record<string, string>,
)[0];
const slugCases = (
  JSON.parse(fixtureText ?? "{}") as {
    cases: { name: string; input: string; expected: string | null }[];
  }
).cases;

const SLUG_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-";

/** Independent reference: ASCII-lowercase, 3 to 49 characters of [a-z0-9-], first not a hyphen, not reserved. */
function referenceSlug(raw: string): string | null {
  let lowered = "";
  for (const ch of raw) {
    lowered += ch >= "A" && ch <= "Z" ? String.fromCharCode(ch.charCodeAt(0) + 32) : ch;
  }
  const chars = Array.from(lowered);
  if (chars.length < 3 || chars.length > 49) return null;
  if (chars[0] === "-") return null;
  if (chars.some((ch) => !SLUG_CHARS.includes(ch))) return null;
  return RESERVED_SLUGS.has(lowered) ? null : lowered;
}

function parseSlug(raw: string): string | null {
  const result = slugSchema.safeParse(raw);
  return result.success ? result.data : null;
}

describe("shared slug fixture", () => {
  it("has cases", () => {
    expect(slugCases.length).toBeGreaterThan(20);
  });
  it.each(slugCases)("$name", ({ input, expected }) => {
    expect(parseSlug(input)).toBe(expected);
  });
});

describe("Property 1: slug validation matches the reference rule", () => {
  // Feature: 04-organization-tenancy, Property 1: Slug validation matches the reference rule
  // **Validates: Requirements 1.4, 1.11, 14.1**
  const slugStrings = fc.oneof(
    fc.string({ maxLength: 60 }),
    fc
      .array(fc.constantFrom(..."abcxyzABCXYZ0189-_. \n\t\u212a\u0130\u0131é"), { maxLength: 60 })
      .map((a) => a.join("")),
    fc.constantFrom(...RESERVED_SLUGS).map((s) => s.toUpperCase()),
    fc.stringMatching(/^[a-zA-Z0-9-]{1,60}$/),
  );

  it("accepts exactly the reference rule and returns the ASCII-lowercased form", () => {
    fc.assert(
      fc.property(slugStrings, (raw) => {
        expect(parseSlug(raw)).toBe(referenceSlug(raw));
      }),
      { numRuns: 500 },
    );
  });

  it("rejects non-ASCII characters, whitespace, and a trailing newline", () => {
    fc.assert(
      fc.property(
        fc.stringMatching(/^[a-z0-9]{3,20}$/),
        fc.constantFrom("\n", " ", "\t", "\u212a", "é", "\u0130"),
        (base, bad) => {
          expect(parseSlug(base + bad)).toBeNull();
          expect(parseSlug(bad + base)).toBeNull();
        },
      ),
    );
  });

  it("normalizes only ASCII A to Z", () => {
    expect(normalizeSlug("ABC-xyz\u212a")).toBe("abc-xyz\u212a");
  });
});

// Control characters are excluded: JavaScript and the Backend disagree on whether some of them are whitespace.
// U+FEFF is excluded because JavaScript trims it and the Backend does not.
const plainChar = fc.string({ unit: "grapheme-ascii" });
const text = (max: number) =>
  fc
    .array(fc.oneof(plainChar, fc.constantFrom("é", "ß", "😀", "\u00a0", " ", "中", "\u2003")), {
      maxLength: max,
    })
    .map((parts) => parts.join(""))
    .filter((value) =>
      Array.from(value).every((ch) => {
        const code = ch.codePointAt(0) ?? 0;
        return !(code <= 0x1f || (code >= 0x7f && code <= 0x9f) || code === 0xfeff);
      }),
    );

const codePoints = (value: string) => Array.from(value).length;

describe("Property 2: application field validation", () => {
  // Feature: 04-organization-tenancy, Property 2: Application field validation
  // **Validates: Requirements 1.3, 7.8, 14.1**
  const CATEGORY = "3f1a9c52-6c1e-4f2b-9d57-2b8f3f6f8e11";

  it("accepts a body exactly when the trimmed lengths and currency satisfy the rules", () => {
    fc.assert(
      fc.property(
        text(130),
        text(1100),
        fc.oneof(
          fc.stringMatching(/^[A-Za-z0-9 ]{0,5}$/),
          fc.constantFrom("PKR", "USD", "pkr", "PK", "PKRR", "PKR\n"),
        ),
        (name, description, currency) => {
          const expected =
            codePoints(name.trim()) >= 3 &&
            codePoints(name.trim()) <= 100 &&
            codePoints(description.trim()) <= 1000 &&
            /^[A-Z]{3}$/.test(currency);
          const result = organizationApplicationSchema.safeParse({
            name,
            slug: "valid-slug",
            category_id: CATEGORY,
            description,
            currency,
          });
          expect(result.success).toBe(expected);
          if (result.success) {
            expect(result.data.name).toBe(name.trim());
            expect(result.data.description).toBe(description.trim());
          }
        },
      ),
      { numRuns: 300 },
    );
  });

  it("counts characters as code points, like the Backend", () => {
    const base = { slug: "valid-slug", category_id: CATEGORY, description: "", currency: "PKR" };
    expect(organizationApplicationSchema.safeParse({ ...base, name: "😀😀" }).success).toBe(false);
    expect(organizationApplicationSchema.safeParse({ ...base, name: "😀😀😀" }).success).toBe(true);
    expect(
      organizationApplicationSchema.safeParse({ ...base, name: "😀".repeat(100) }).success,
    ).toBe(true);
    expect(
      organizationApplicationSchema.safeParse({ ...base, name: "😀".repeat(101) }).success,
    ).toBe(false);
  });

  it("rejects NUL characters, which PostgreSQL cannot store", () => {
    const base = { slug: "valid-slug", category_id: CATEGORY, description: "", currency: "PKR" };
    expect(organizationApplicationSchema.safeParse({ ...base, name: "ab\u0000cd" }).success).toBe(
      false,
    );
    expect(settingsSchema.safeParse({ description: "a\u0000" }).success).toBe(false);
    expect(decisionSchema.safeParse({ decision: "reject", reason: "a\u0000b" }).success).toBe(
      false,
    );
  });

  it("applies the same name and description rule to settings, and needs one field", () => {
    fc.assert(
      fc.property(
        fc.option(text(130), { nil: undefined }),
        fc.option(text(1100), { nil: undefined }),
        (name, description) => {
          const body: Record<string, string> = {};
          if (name !== undefined) body.name = name;
          if (description !== undefined) body.description = description;
          const expected =
            (name !== undefined || description !== undefined) &&
            (name === undefined ||
              (codePoints(name.trim()) >= 3 && codePoints(name.trim()) <= 100)) &&
            (description === undefined || codePoints(description.trim()) <= 1000);
          expect(settingsSchema.safeParse(body).success).toBe(expected);
        },
      ),
      { numRuns: 300 },
    );
  });

  it("requires a 1 to 500 character reason for reject and suspend only", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("approve", "reject", "suspend", "reinstate"),
        fc.option(text(520), { nil: undefined }),
        (decision, reason) => {
          const trimmed = reason?.trim();
          const reasonOk =
            trimmed === undefined || (trimmed.length >= 1 && codePoints(trimmed) <= 500);
          const needs = decision === "reject" || decision === "suspend";
          const expected = reasonOk && (!needs || trimmed !== undefined);
          const body = reason === undefined ? { decision } : { decision, reason };
          expect(decisionSchema.safeParse(body).success).toBe(expected);
        },
      ),
      { numRuns: 300 },
    );
  });
});

describe("Property 21: current organization resolution", () => {
  // Feature: 04-organization-tenancy, Property 21: Current organization resolution
  // **Validates: Requirements 14.5**
  const ids = fc.uuid();
  const lists = fc.uniqueArray(ids, { maxLength: 6 }).map((list) => list.map((id) => ({ id })));

  it("returns the stored ID when listed, otherwise the first listed ID, otherwise null", () => {
    fc.assert(
      fc.property(
        fc.option(ids, { nil: undefined }),
        fc.option(ids, { nil: null }),
        lists,
        (stored, other, items) => {
          const candidate = stored ?? other;
          const result = resolveCurrentOrganization(candidate, items);
          if (candidate != null && items.some((item) => item.id === candidate)) {
            expect(result).toBe(candidate);
          } else {
            expect(result).toBe(items[0]?.id ?? null);
          }
        },
      ),
      { numRuns: 300 },
    );
  });

  it("uses a different storage key for different users and round-trips through storage", () => {
    fc.assert(
      fc.property(ids, ids, ids, (userA, userB, organizationId) => {
        fc.pre(userA !== userB);
        expect(storageKey(userA)).not.toBe(storageKey(userB));
        const memory = new Map<string, string>();
        const storage = {
          getItem: (key: string) => memory.get(key) ?? null,
          setItem: (key: string, value: string) => void memory.set(key, value),
          removeItem: (key: string) => void memory.delete(key),
        };
        writeStored(userA, organizationId, storage);
        expect(readStored(userA, storage)).toBe(organizationId);
        expect(readStored(userB, storage)).toBeNull();
        writeStored(userA, null, storage);
        expect(readStored(userA, storage)).toBeNull();
      }),
    );
  });
});

describe("Property 22: the organization ID appears only in the path", () => {
  // Feature: 04-organization-tenancy, Property 22: Organization ID appears only in the path
  // **Validates: Requirements 14.16**
  afterEach(() => {
    configureApiFetch();
    vi.restoreAllMocks();
  });

  const anyId = fc
    .oneof(
      fc.uuid(),
      fc.string({ minLength: 1, maxLength: 24 }),
      fc.constantFrom("a/b", "a?b=1", "a#b", "x y", "a.b", "...", "a%2eb"),
    )
    .filter((id) => id !== "." && id !== "..");
  // "." and ".." (also as %2e) are not generated: URL parsing treats them as dot segments. Real IDs
  // are server-issued UUIDs, and the Backend returns 404 for anything that is not one.
  const suffix = fc.constantFrom("", "decision", "/ownership-transfer");

  it("orgPath keeps the ID inside one path segment", () => {
    fc.assert(
      fc.property(anyId, suffix, (id, tail) => {
        const url = new URL(`http://api.test/api/v1${orgPath(id, tail)}`);
        expect(url.search).toBe("");
        expect(url.hash).toBe("");
        const segments = url.pathname.split("/");
        expect(segments.slice(0, 4)).toEqual(["", "api", "v1", "organizations"]);
        expect(decodeURIComponent(segments[4] ?? "")).toBe(id);
      }),
      { numRuns: 300 },
    );
  });

  function wrapperFor(client: QueryClient) {
    function Wrapper({ children }: { children: ReactNode }) {
      return createElement(QueryClientProvider, { client }, children);
    }
    return Wrapper;
  }

  function stubFetch() {
    const calls: { url: string; init: RequestInit }[] = [];
    const stub = vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ id: "x" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    configureApiFetch({
      apiBase: async () => "http://api.test/api/v1",
      getToken: async () => "token",
      refresh: async () => null,
      signOut: async () => undefined,
      fetch: stub as unknown as typeof fetch,
    });
    return calls;
  }

  it("the request helpers never send the ID in a header, query, or body", async () => {
    await fc.assert(
      fc.asyncProperty(fc.uuid(), async (id) => {
        const calls = stubFetch();
        const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        const wrapper = wrapperFor(client);

        const read = renderHook(() => useOrganization(id), { wrapper });
        await waitFor(() => expect(read.result.current.isSuccess).toBe(true));

        const update = renderHook(() => useUpdateOrganization(id), { wrapper });
        await update.result.current.mutateAsync({ name: "Renamed Org" });

        const decide = renderHook(() => useDecideOrganization(), { wrapper });
        await decide.result.current.mutateAsync({ organizationId: id, decision: "approve" });

        expect(calls.length).toBeGreaterThanOrEqual(3);
        for (const { url, init } of calls) {
          const parsed = new URL(url);
          expect(parsed.search).toBe("");
          expect(parsed.pathname).toContain(id);
          expect(JSON.stringify(init.headers ?? {})).not.toContain(id);
          expect(String(init.body ?? "")).not.toContain(id);
        }
        client.clear();
      }),
      { numRuns: 15 },
    );
  });
});
