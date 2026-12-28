# Implementation Plan: UI Alignment (05b)

## Overview

Frontend only. Tokens first, then primitives, then layouts, then pages, then tests and docs. Behavior, routes, and API calls do not change.

## Tasks

- [x] 1. Decision and dependencies
  - [x] 1.1 Record ADR-014 and UI-1 in `docs/ARCHITECTURE_DECISIONS.md`
    - _Requirements: 1.1_
  - [x] 1.2 List the four new packages with purpose and license in `docs/DEPENDENCIES.md`, then install them
    - `@fontsource/wix-madefor-display`, `@fontsource/instrument-sans`, `@fontsource/spline-sans-mono`, `lucide-react`
    - _Requirements: 2.4, 2.5_

- [x] 2. Tokens and fonts
  - [x] 2.1 Write the `@theme` tokens, shadcn aliases, pinned container widths, and base styles in `src/index.css`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_
  - [x] 2.2 Import the fonts in `main.tsx`. Make `cn` aware of the type scale in `lib/utils.ts`
    - _Requirements: 2.1, 2.2, 3.7_

- [x] 3. Shared primitives
  - [x] 3.1 Restyle Button, Input, Textarea, Label, Form message, Alert, Select, and Alert Dialog. Add Card
    - _Requirements: 3.1 to 3.7_

- [x] 4. Layouts and shared components
  - [x] 4.1 `BrandMark`, `SiteFooter`, `PageHeader`, `StatusBadge`, and the states
    - _Requirements: 4.1, 5.4, 6.1_
  - [x] 4.2 Rebuild `AuthLayout`
    - _Requirements: 4.1, 4.2, 6.4_
  - [x] 4.3 Build `AppShell` and remove `app-header.tsx`
    - _Requirements: 4.3, 4.4, 4.5, 4.6, 6.4_
  - [x] 4.4 Sign-out destination in `session-store.tsx` and `route-guard.tsx`
    - _Requirements: 7.1, 7.2, 7.3_

- [x] 5. Pages
  - [x] 5.1 Landing and not-found
    - _Requirements: 5.1, 5.5_
  - [x] 5.2 Sign-up, sign-in, forgot password, reset password, verify email, and the verification notice
    - _Requirements: 5.2, 5.6_
  - [x] 5.3 Profile, organizations list, create organization, organization layout and home, status screen, platform review, and the switcher
    - _Requirements: 5.3, 5.4, 5.6, 5.7, 6.2, 6.3_

- [x] 6. Tests
  - [x] 6.1 Component tests for the shared components and primitives
    - _Requirements: 8.2, 8.3_
  - [x] 6.2 App_Shell tests, including sign-out and session loss
    - _Requirements: 4.4, 4.5, 7.1, 7.2, 8.2_
  - [x] 6.3 Update the two landing placeholder tests and the tenancy sign-out helper. Run every Vitest and Playwright test
    - _Requirements: 7.4, 8.1_

- [x] 7. Documentation and gates
  - [x] 7.1 Update the README, and record F-6 as fixed in the 04 review
    - _Requirements: 8.4_
  - [x] 7.2 Run `npm run check` and the Playwright suites, and confirm that no backend file changed
    - _Requirements: 8.5_
