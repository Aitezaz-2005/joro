# Requirements Document: UI Alignment (05b)

## Introduction

Joro's screens work but are unstyled. The shadcn/ui primitives reference color variables (`destructive`, `input`, `ring`, `muted-foreground`) that were never defined, so error text has no color and focus rings are faint. This spec aligns the existing frontend with the **Official Blue** Stitch theme chosen by the user (ADR-014, decision UI-1).

It is a presentation change only. No product feature is added, no backend file changes, and no route, request, or response changes. It also fixes the Stage 3 Playwright sign-out test, which failed because sign-out left the app on `/sign-in?next=...` (review finding F-6 of `04-organization-tenancy`).

Visual references: `design/stitch_remix_of_joro_community_operations_platform - Official Blue theme/.../<screen>/screen.png` and `code.html`. The HTML is a reference, not source code.

## Glossary

- **Theme_Tokens**: CSS custom properties in Tailwind v4 `@theme` (colors, radius, spacing, type scale, fonts, motion) taken from the Official Blue `tailwind.config`.
- **Shared_Primitives**: `components/ui/button.tsx`, `input.tsx`, `label.tsx`, `alert.tsx`, `select.tsx`. `textarea.tsx`, `form.tsx`, and `alert-dialog.tsx` follow the same tokens.
- **Auth_Layout**: the public layout for sign-up, sign-in, forgot password, reset password, and verify email. It has a brand header, a centered card, and a footer.
- **App_Shell**: the signed-in layout. It has a brand, the organization switcher, primary navigation, a user block with sign-out, and a footer.
- **Screen_States**: loading, empty, error (with retry), and permission-denied.
- **Explicit_Sign_Out**: the user pressing "Sign out". The other way a session ends is a failed token refresh or an `account_disabled` response, which this spec calls a session loss.

## Requirements

### Requirement 1: Theme tokens

**User Story:** As a developer, I want the Official Blue values available as Tailwind utilities, so that every screen uses one consistent palette and scale.

#### Acceptance Criteria

1. THE Frontend SHALL define the Official Blue light colors as Theme_Tokens: primary, on-primary, primary-container, on-primary-container, secondary and tertiary with their containers, error, success, warning, and info with their containers, background, surface and the five surface-container levels, on-surface, on-surface-variant, outline, outline-variant, and inverse-surface.
2. THE Frontend SHALL map the shadcn/ui semantic variables (`background`, `foreground`, `card`, `popover`, `primary`, `primary-foreground`, `muted`, `muted-foreground`, `accent`, `accent-foreground`, `destructive`, `border`, `input`, `ring`) to those tokens, so that existing component classes resolve.
3. THE Frontend SHALL define the radius scale (`sm` 8 px, default 10 px, `md` 12 px, `lg` 14 px), the spacing scale (4, 8, 16, 24, 32, 48, 64 px, as a 4 px base unit), the type scale (`display-lg` to `mono-md`, with line height, letter spacing, and weight), and the three motion durations.
4. THE spacing tokens SHALL NOT change the container width utilities (`max-w-sm` to `max-w-5xl`), which SHALL keep their Tailwind default widths.
5. THE Frontend SHALL NOT add a dark theme.

### Requirement 2: Fonts and icons

**User Story:** As a user, I want the designed typography and recognizable icons, so that the product feels consistent and calm.

#### Acceptance Criteria

1. THE Frontend SHALL use Wix Madefor Display for headings, Instrument Sans for body text and labels, and Spline Sans Mono for codes, IDs, and times.
2. THE fonts SHALL be self-hosted from the application bundle, and no page SHALL request a third-party font or icon host at runtime.
3. THE Frontend SHALL use one icon set, `lucide-react` (the library named in `components.json`). Icons that only decorate SHALL be `aria-hidden`, and an icon-only button SHALL have an accessible name.
4. BEFORE any dependency is installed, each new package SHALL be listed with its purpose, license, and size note in `docs/DEPENDENCIES.md`.
5. THE Frontend SHALL add no dependency other than the font packages and `lucide-react`.

### Requirement 3: Shared primitives

**User Story:** As a developer, I want Button, Input, Label, Alert, and Select styled once, so that pages do not repeat styling.

#### Acceptance Criteria

1. THE Button SHALL provide the variants `default` (primary), `outline`, `ghost`, `secondary`, `destructive`, and `link`, and the sizes `sm`, `default`, `lg`, and `icon`, with a visible focus ring and a disabled style.
2. THE Input, Textarea, and Select trigger SHALL share one field style: surface background, outline-variant border, `md` radius, primary focus ring, and error border and ring WHEN `aria-invalid` is true.
3. THE Label SHALL use the `label-lg` type token. THE form message SHALL use the error color.
4. THE Alert SHALL provide the variants `default`, `info`, `success`, `warning`, and `destructive`, each using its container color, and SHALL keep `role="alert"` by default and accept an override (for example `role="status"`).
5. THE Select content and items SHALL use the surface, outline-variant, and primary-container tokens.
6. Pages SHALL use the Shared_Primitives rather than restating their styles.
7. Every class-merging call SHALL go through one `cn` helper that knows the custom type-scale classes, so that `text-label-lg` and a color class such as `text-on-primary` are both kept.

### Requirement 4: Layouts

**User Story:** As a user, I want the same frame on every screen, so that I always know where I am and how to leave.

#### Acceptance Criteria

1. THE Auth_Layout SHALL show a brand header (logo mark and "Joro", linking to `/`) with one contextual action, a centered card with the page title and an optional description, and a footer with the copyright line.
2. THE Auth_Layout background SHALL use the light grid pattern from the design without gradients that reduce text contrast.
3. THE App_Shell SHALL show the brand, the organization switcher, navigation links to "My organizations", "Overview" (WHEN a current organization exists), "Review organizations" (WHEN the user is a Platform Administrator), and "Profile", the signed-in display name (`data-testid="header-display-name"`), a "Sign out" button, and a footer.
4. THE App_Shell SHALL render each navigation link and the switcher once in the DOM. On viewports narrower than 768 px, THE navigation and user block SHALL collapse behind a "Menu" button with `aria-expanded` and `aria-controls`, and the switcher SHALL stay visible.
5. THE current page's navigation link SHALL be marked with `aria-current="page"`.
6. THE App_Shell SHALL NOT link to any route that does not exist.

### Requirement 5: Pages

**User Story:** As a user, I want every screen to look like the chosen design, so that the product is coherent.

#### Acceptance Criteria

1. THE landing page SHALL follow `public_landing_page_official_blue`: header, hero with the primary actions, a three-step "How it works" section that describes only delivered behavior, and a footer. It SHALL NOT show pricing, testimonials, statistics, a contact form, or university wording.
2. THE sign-up, sign-in, forgot password, reset password, and verify email screens SHALL follow `sign_up_desktop` and `sign_up_mobile` inside the Auth_Layout.
3. THE profile, organizations list, create organization, organization home, organization status, and platform review screens SHALL follow the `organization_dashboard` and `members_desktop` patterns (page header, cards, table) inside the App_Shell.
4. THE organization and platform statuses SHALL appear as status badges: `approved` success, `pending` warning, `rejected` error, `suspended` neutral.
5. THE not-found page SHALL use the same frame and keep the "Back to home" link.
6. Every user-visible string, label, heading, button name, and `data-testid` that an existing test reads SHALL keep its text, except the placeholder copy of the landing page, which this spec replaces.
7. Organization names, descriptions, and reasons SHALL still render as plain text.

### Requirement 6: Screen states and mobile

**User Story:** As a user on any device, I want clear feedback when data is loading, missing, failing, or not mine to see.

#### Acceptance Criteria

1. THE Frontend SHALL provide shared `LoadingState`, `EmptyState`, `ErrorState`, and `PermissionDeniedState` components. Loading SHALL use `role="status"` with `aria-live="polite"`. Error and permission-denied SHALL use an Alert. Error SHALL offer "Retry" WHEN a retry function is given.
2. THE profile, organizations list, create organization, organization layout and home, and platform review screens SHALL use the shared states for every state they have (loading, empty WHERE a list exists, error, permission-denied WHERE the API can return 403).
3. Every screen SHALL have no horizontal scroll at a 320 px viewport, and tables SHALL scroll inside their own container.
4. Interactive targets in the App_Shell and Auth_Layout SHALL be at least 40 px high on mobile.

### Requirement 7: Sign-out destination

**User Story:** As a user who signs out on a shared device, I want the next person to start from a clean sign-in page, so that they are not sent to my last page.

#### Acceptance Criteria

1. WHEN an Explicit_Sign_Out completes, THE Frontend SHALL navigate to `/sign-in` with no `next` parameter.
2. WHEN a session loss happens on a protected page, THE Frontend SHALL keep redirecting to `/sign-in?next=<current path>`, so that the user returns after signing in again.
3. WHEN an unauthenticated visitor opens a protected page directly, THE Frontend SHALL keep redirecting to `/sign-in?next=<path>`.
4. THE Stage 3 Playwright test SHALL pass unchanged, and the `04-organization-tenancy` sign-out helper SHALL expect plain `/sign-in` again.

### Requirement 8: Tests and documentation

**User Story:** As a reviewer, I want the change verified and the docs current.

#### Acceptance Criteria

1. All existing Vitest and Playwright tests SHALL pass. The only test edits allowed are the two landing-page tests that assert the replaced placeholder copy, and the tenancy sign-out helper. That helper expects plain `/sign-in` again (Requirement 7.4) and opens the mobile "Menu" before pressing "Sign out" (Requirement 4.4).
2. THE Frontend SHALL add component tests for every new shared component and every restyled primitive (variants, ARIA, states, App_Shell navigation, mobile menu toggle, sign-out destination).
3. Axe checks SHALL find no violations on the Auth_Layout, the App_Shell, and the landing page.
4. THE README SHALL describe what is delivered (authentication and profiles, organization tenancy, platform review, the theme) and how to run the database tests, instead of saying that only the foundation exists.
5. `npm run check` (lint, typecheck, format, tests, build) SHALL pass, and no backend file SHALL change.
