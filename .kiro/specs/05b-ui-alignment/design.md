# Design Document: UI Alignment (05b)

## Overview

All work is in `frontend/`. The theme becomes Tailwind v4 `@theme` tokens in `src/index.css`. The five Shared_Primitives are restyled with those tokens. A small set of layout and state components carries the frame that every page uses. Pages keep their logic, queries, mutations, and accessible names, and only change markup and classes.

## Decisions

| ID | Decision | Reason |
|---|---|---|
| U-1 | Token names follow the design without the `light-` prefix (`bg-primary`, `text-on-surface`, `bg-surface-container-low`, `border-outline-variant`). | Readable classes that match the reference HTML. No dark theme, so no prefix is needed. |
| U-2 | shadcn semantic variables are aliases of the tokens. The design's `accent` (`#1D4ED8`) is not used, and shadcn `accent` means the hover background (`primary-container`). | Keeps upstream shadcn component classes working without edits. |
| U-3 | The spacing tokens are the Tailwind numeric scale with `--spacing: 4px`: xs `1`, sm `2`, md `4`, lg `6`, xl `8`, 2xl `12`, 3xl `16` (so `p-4` is 16 px). No named `--spacing-md` keys. | The design scale is a 4 px grid. A build showed that named keys also feed `max-w-*` (`max-w-xl` compiled to `var(--spacing-xl)`, which is 32 px), and pinning `--container-*` does not win. The numeric scale gives the exact design values with no collision. |
| U-4 | Fonts come from `@fontsource/*` (weights 400 to 700 for Instrument Sans, 600 and 700 for Wix Madefor Display, 500 for Spline Sans Mono), imported in `main.tsx`. | Self-hosted. No Google Fonts request, no CSP change. Vitest does not load `main.tsx`, so tests are unaffected. |
| U-5 | Icons come from `lucide-react`. | Named in `components.json`, tree-shaken per icon, and covers every glyph the design uses (logo link, eye, menu, check, alert, shield, building). |
| U-6 | One `cn` in `src/lib/utils.ts`, built with `extendTailwindMerge` that registers the custom `text-*` sizes. The `ui/*` files that import `cn` from the `cn` package switch to it. | Plain `tailwind-merge` reads `text-label-lg` as a color and drops it when a color class follows. The unused `cn` package is left installed, because removing a dependency is outside this spec. |
| U-7 | The App_Shell renders one `<aside>`. On mobile it is a top bar: brand, menu button, switcher, then a collapsible panel holding the navigation and user block. On `md` and wider it is a fixed sidebar. | Each link exists once in the DOM, so tests that query by role still find exactly one element. No dialog, so no focus trap is needed. |
| U-8 | Explicit sign-out goes through `useSession().signOut()`. The provider remembers the intent and marks the next `SIGNED_OUT` state as `signedOutByUser`. `RequireAuth` then redirects to plain `/sign-in`. Any other `SIGNED_OUT` keeps `next`. | See "Sign-out destination" below. |
| U-9 | The landing page keeps only true content: a hero, three steps (apply, review by a Platform Administrator, run the workspace), and calls to action. It shows "Open Joro" instead of the sign-in actions when the visitor is signed in. | Product rules: no fake statistics, pricing, or university wording. |
| U-10 | Statuses render through `StatusBadge` with tones mapped once in `components/status-badge.tsx`. Badge children are plain text, so "Approved · Owner" stays one text node that existing tests can find. | Consistent and test-safe. |

## Sign-out destination (the Stage 3 test)

**Cause.** `AppHeader` called the auth client's `signOut()`. The `SIGNED_OUT` event set the session to unauthenticated, and `RequireAuth` on the current protected route then rendered `<Navigate to="/sign-in?next=<current path>">` before the header's own `navigate("/sign-in")` ran. The URL kept the previous user's location.

**Choice: change the behavior, keep the test.** The test expresses the correct behavior. A `next` parameter exists to return a user to where they were interrupted: a deep link opened while signed out, or a session that expired. A deliberate sign-out is not an interruption. Carrying `next` there causes three problems:

1. On a shared device, the next person who signs in is sent to the previous user's page.
2. The URL exposes the previous user's location, for example `/organizations/<id>`.
3. The behavior differs from the sign-out button's own intent, `navigate("/sign-in")`.

Session loss keeps the `next` parameter (Requirement 7.2).

**Mechanism.** `SessionProvider` exposes `signOut()`. It sets a ref `explicitSignOut = true` before calling the auth client. The `SIGNED_OUT` listener copies the ref into state as `signedOutByUser` and clears it. Any `SIGNED_IN` clears the flag too. `RequireAuth` reads the flag. `apiFetch`'s automatic sign-out on a refresh failure or on `account_disabled` still calls the auth client directly, so it keeps `next`.

## Components

| Path | Purpose |
|---|---|
| `components/brand.tsx` | `BrandMark` (logo square with a lucide icon, plus the "Joro" wordmark), as a link to `/` |
| `components/site-footer.tsx` | Copyright line and tagline. No links to pages that do not exist |
| `components/auth-layout.tsx` | `AuthLayout` (props: `title`, `description`, `action`, `children`) and the existing `AuthField` |
| `components/app-shell.tsx` | `AppShell` (sidebar or top bar, navigation, user block, sign-out, footer). Replaces `app-header.tsx` |
| `components/page-header.tsx` | `PageHeader` (title, description, actions, optional eyebrow) |
| `components/states.tsx` | `LoadingState`, `EmptyState`, `ErrorState`, `PermissionDeniedState`. `route-guard.tsx` re-exports the old three names |
| `components/status-badge.tsx` | `StatusBadge` (tones) and `OrganizationStatusBadge` |
| `components/ui/card.tsx` | `Card`, `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardFooter` (shadcn shape) |

## Page mapping

| Route | Reference | Notes |
|---|---|---|
| `/` | `public_landing_page_official_blue` | Hero, three steps, call to action, footer |
| `/sign-up`, `/sign-in`, `/forgot-password`, `/reset-password`, `/verify-email` | `sign_up_desktop`, `sign_up_mobile` | Header action: "Sign in" or "Create account". No "Full name" field (no such behavior) |
| `/profile` | `organization_dashboard` | Page header, profile card, display name card, deactivation card |
| `/organizations` | `members_desktop` list pattern | Card list with badges |
| `/organizations/new` | `sign_up_desktop` form inside the shell | Form card |
| `/organizations/:id` | `organization_dashboard` | Page header with badge, detail card, settings card. Status screen as a centered card |
| `/platform/organizations` | `members_desktop` | Filter, table in a card, badges, decision buttons |
| `*` | Auth frame | Not-found card |

## Testing

- `src/components/__tests__/shared-components.test.tsx`: the primitives' variants and ARIA, `StatusBadge` tones, the states, `PageHeader`, `BrandMark`, `AuthLayout` (axe), and the `cn` merge behavior.
- `src/components/__tests__/app-shell.test.tsx`: the nav set for a member and for an administrator, a single DOM instance, `aria-current`, the menu toggle, axe, sign-out to plain `/sign-in`, and session loss keeping `next`.
- Landing: axe, and no out-of-scope words. The two placeholder tests (`router.test.tsx`, `e2e/smoke.spec.ts`) assert the new hero.
- Existing suites run unchanged except for Requirement 8.1. The Playwright suite runs at the end, including the 320 px checks.
