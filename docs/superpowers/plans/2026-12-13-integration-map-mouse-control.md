# Integration Map Mouse Zoom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable mouse-wheel zoom on the Integration map.

**Architecture:** Configure Leaflet's existing Integration map with `scrollWheelZoom: true`, matching the primary maps in Labor, Villages, and the Real Estate overview. Leave the other map interactions, Service layers, and radius layer unchanged.

**Tech Stack:** Django templates, existing Django tests, Leaflet 1.9.4.

**Spec:** [2026-12-13-integration-map-mouse-control-design.md](../specs/2026-12-13-integration-map-mouse-control-design.md)

## Global Constraints

- Enable Leaflet wheel zoom for `#integration-map`.
- Preserve Leaflet's existing drag-to-pan and double-click zoom behavior.
- Keep Service filters, radius circles, map bounds, and other page scrolling unchanged.
- Follow the existing `scrollWheelZoom: true` pattern used by Labor, Villages, and the Real Estate overview map.
- Add no dependencies, routes, or data sources.

## Review Focus

- **Wheel capture boundary:** Scrolling over the map should zoom the map; scrolling outside it should still scroll the page. Verify both in the browser.
- **Drag-to-pan:** Enabling wheel zoom must not disable existing mouse dragging. Verify by dragging the map in the browser.

---

### Task 1: Enable mouse-wheel zoom on the Integration map

**Files:**
- Modify: `templates/integration/integration.html`
- Modify: `README.md`

**Interfaces:**
- Consumes: the existing `#integration-map` initialization and rendered Integration page.
- Produces: a Leaflet map with `scrollWheelZoom: true`; all other map behavior remains unchanged.

- [x] **Step 1: Reproduce the disabled mouse-wheel behavior**

Open `/integration/` in the browser, record the map's current zoom/tile level, and scroll the wheel over the map.

- [x] **Step 2: Verify the reproduction**

Expected: the map zoom/tile level remains unchanged because Integration currently sets `scrollWheelZoom: false`.

- [x] **Step 3: Enable wheel zoom**

Change the `L.map(mapElement, ...)` options in `templates/integration/integration.html` to `scrollWheelZoom: true`. Update the README map description to mention mouse-wheel zoom; do not change other interactions or map layers.

- [x] **Step 4: Run regression tests and browser checks**

Run:

```powershell
uv run python manage.py test apps.integration.tests apps.integration.test_mobile_navigation apps.villages.tests -v 1
uv run python manage.py check
git diff --check
```

In the browser, repeat the same wheel action and verify the map zoom/tile level changes; verify dragging still pans the map and scrolling outside the map still scrolls the page.

- [ ] **Step 5: Commit**

```powershell
git add templates/integration/integration.html README.md
git add -f docs/superpowers/specs/2026-12-13-integration-map-mouse-control-design.md docs/superpowers/plans/2026-12-13-integration-map-mouse-control.md
git commit -m "feat: enable mouse wheel zoom on integration map" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```
