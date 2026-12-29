# Design

- Source of truth is the Official Blue theme in `design/` (`screen.png` and `code.html`). Match layout, spacing, colors, type, radius, icons, states and mobile layout. Use only existing tokens and shared components.
- Screens without a design are composed from the closest designed screen and listed in `docs/DESIGN_GAPS.md`. Never invent a new visual style.
- Never paste Stitch HTML directly. Rebuild it as reusable React components.
- Accessibility fixes are allowed and listed in `docs/DESIGN_DEVIATIONS.md`.
