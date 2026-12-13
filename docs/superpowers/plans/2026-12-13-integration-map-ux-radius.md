# Integration Map UX, Mobile Navigation, and Radius Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Integration map usable on mobile, improve its Service filters, and add independently toggleable 2 km circles around rental locations.

**Architecture:** First adapt the shared page shell so the sidebar becomes an accessible drawer below Tailwind's `lg` breakpoint, while the desktop layout remains unchanged. Then replace the map's built-in layer control with a responsive Tailwind filter panel and add an independent Leaflet circle layer around the existing `realestate` markers.

**Tech Stack:** Django templates, existing Tailwind setup, Leaflet 1.9.4, Django tests, Playwright browser smoke checks; no new dependencies.

**Spec:** [2026-12-13-integration-map-ux-radius-design.md](../specs/2026-12-13-integration-map-ux-radius-design.md)

## Global Constraints

- Keep all existing service markers and privacy boundaries unchanged.
- Show 2,000 m circles around the seven rental locations by default, with an independent visibility toggle.
- Circles are visual references only; never hide service markers based on distance.
- Do not recalculate business evidence or alter the existing 2 km baseline.
- Keep popup rendering via DOM nodes and `textContent`; do not interpolate source values into HTML.
- Below Tailwind's `lg` breakpoint, use a full-width header/content layout and an accessible toggleable navigation drawer; preserve desktop navigation at `lg` and above.
- Add no dependencies, routes, or data sources.

## Review Focus

- **Missing service records:** A zero-count service must not produce an error or unusable control. Pin this with an empty/partial snapshot view test and browser check.
- **Empty listing locations:** No radius circles should be created when there are no rental markers; the radius control should be disabled or clearly unavailable. Pin this in an empty-map test.
- **Visibility state drift:** Select-all, clear-all, and individual service toggles must stay synchronized. Pin panel control hooks in view tests and verify actual layer visibility in the browser.
- **Out-of-radius markers:** Markers outside the circles must remain visible when their service is enabled. Pin this in the browser smoke check.
- **Mobile navigation state:** The drawer must not trap focus while closed and must remain keyboard-operable when open. Pin the DOM controls in a view test and drawer behavior in the browser.
- **Mobile layout:** At a 390 px viewport, the map and its filter controls must fit the viewport without horizontal overflow. Pin this in the browser smoke check.

---

**Execution note:** The map filter panel and initial radius layer were implemented before the shared mobile-shell constraint was found. Their view tests were observed failing before that implementation and passing afterward. Preserve this work; add the shared mobile navigation first, then complete remaining map verification and the radius-distance contract test.

### Task 1: Make the shared navigation usable on mobile

**Files:**
- Modify: `templates/base.html`
- Test: `apps/integration/test_mobile_navigation.py`

**Interfaces:**
- Produces: `#mobile-nav-toggle` controlling `#primary-sidebar`, plus `#mobile-nav-backdrop`; `aria-expanded` reflects drawer state.
- Desktop layout remains fixed-sidebar with the menu button hidden at `lg` and above; mobile layout uses `main` at full width with no desktop offset.

- [x] **Step 1: Write a failing mobile navigation view test**

Add `MobileNavigationTemplateTests.test_base_layout_exposes_accessible_mobile_navigation` in `apps/integration/test_mobile_navigation.py`. Render the base template and assert it contains the menu button with `aria-controls="primary-sidebar"` and `aria-expanded="false"`, the sidebar with `id="primary-sidebar"`, and the backdrop with `id="mobile-nav-backdrop"`.

- [x] **Step 2: Run the test and verify it fails**

Run: `uv run python manage.py test apps.integration.test_mobile_navigation -v 2`

Expected: FAIL because the shared base template has no mobile drawer controls.

- [x] **Step 3: Implement the responsive shared navigation**

In `templates/base.html`, keep the current fixed sidebar and offsets at `lg` and above. Below `lg`, let the sidebar slide in from the left with a backdrop, add a menu button in the full-width top navigation, remove the main `ml-64` offset, and add `min-w-0` to the flex content wrapper. Keep the drawer closed/inert initially; keep `aria-expanded` synchronized; close on Escape, backdrop click, or navigation-link selection; return focus to the toggle on Escape/backdrop close.

- [x] **Step 4: Run the view test and browser-check the shell**

Run: `uv run python manage.py test apps.integration.test_mobile_navigation -v 2`

Expected: PASS.

In the browser, at 390 px width verify the page has no horizontal overflow and the Integration map uses the available content width; open the drawer, close it with Escape and backdrop, and confirm the desktop sidebar remains unchanged at desktop width.

- [x] **Step 5: Commit the responsive shell**

```powershell
git add templates/base.html apps/integration/test_mobile_navigation.py
git commit -m "fix: make navigation responsive on mobile" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

### Task 2: Complete the responsive map filters and 2 km rental-radius layer

**Files:**
- Modify: `templates/integration/integration.html`
- Modify: `apps/integration/views.py`
- Test: `apps/integration/tests.py`
- Modify: `README.md`
- Create: `docs/superpowers/specs/2026-12-13-integration-map-ux-radius-design.md`
- Create: `docs/superpowers/plans/2026-12-13-integration-map-ux-radius.md`

**Interfaces:**
- Depends on Task 1's full-width mobile content shell.
- Consumes: `map_markers` JSON payload in `#integration-map-data`, with marker `service`, `latitude`, and `longitude` fields.
- Produces: `map_rental_marker_count` in the view context; `#map-service-filters` with one labeled toggle per service, per-service marker counts, select-all/clear-all buttons, and an independent `#map-radius-toggle`.
- Produces: one Leaflet `L.layerGroup()` for each service and one `L.layerGroup()` containing `L.circle([latitude, longitude], {radius: 2000})` for every `realestate` marker.
- Radius circles are enabled by default and do not filter any service layer.

- [x] **Step 1: Add a failing test for the configured radius distance**

Add `test_map_radius_layer_uses_configured_distance` to `IntegrationViewTests`. Assert the radius control exposes `data-radius-meters="2000"` and that the view exposes seven rental marker centers. This binds the UI's 2 km control value to the Leaflet circle creation logic.

- [x] **Step 2: Run the focused map tests**

Run:

```powershell
uv run python manage.py test apps.integration.tests.IntegrationViewTests.test_map_radius_layer_uses_configured_distance apps.integration.tests.IntegrationViewTests.test_view_renders_responsive_service_filters_and_radius_control apps.integration.tests.IntegrationViewTests.test_radius_control_is_unavailable_without_rental_markers -v 2
```

Expected: The new radius-distance test FAILS because the radius input does not yet expose the distance value; the existing responsive-panel and empty-listing tests PASS.

The missing-attribute assertion was first observed failing in the responsive-panel test, then isolated into the dedicated radius contract test.

- [x] **Step 3: Connect the displayed distance to Leaflet circles**

Add `data-radius-meters="2000"` to `#map-radius-toggle` and have the `L.circle` constructor read that value rather than duplicating a radius literal. Keep seven circles for seven rental markers, place them below service markers, disable the radius toggle without rental markers, and keep this layer independent of Service filters.

- [x] **Step 4: Update the Integration map documentation**

Update the `/integration/` README map description to mention responsive Service filters and the optional 2 km circles around rental locations, explicitly stating that the circles are visual references rather than distance filters.

- [x] **Step 5: Run focused and full verification**

Run:

```powershell
uv run python manage.py test apps.integration.tests.IntegrationViewTests -v 2
uv run python manage.py test apps.integration.tests apps.integration.test_mobile_navigation apps.villages.tests -v 1
uv run python manage.py check
git diff --check
```

In the browser, verify the drawer and full-width layout at 390 px, confirm seven circles at 2,000 m each, toggle radius and Service layers independently, and confirm markers outside the rings remain visible.

- [x] **Step 6: Commit the UX and radius layer**

```powershell
git add templates/integration/integration.html apps/integration/tests.py apps/integration/views.py README.md
git add -f docs/superpowers/specs/2026-12-13-integration-map-ux-radius-design.md docs/superpowers/plans/2026-12-13-integration-map-ux-radius.md
git commit -m "feat: improve integration map filters" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```
