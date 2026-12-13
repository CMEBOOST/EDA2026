# Design: Mouse Controls for the Integration Map

## Intent

Allow users to zoom the Integration map with the mouse wheel, matching the primary maps in other services.

## Goals and Constraints

- Enable Leaflet wheel zoom for `#integration-map`.
- Preserve Leaflet's existing drag-to-pan and double-click zoom behavior.
- Keep Service filters, radius circles, map bounds, and other page scrolling unchanged.
- Follow the existing `scrollWheelZoom: true` pattern used by Labor, Villages, and the Real Estate overview map.

## Non-Goals

- Do not add custom zoom buttons, modifier-key behavior, or a separate map control.
- Do not change interactions on other Service maps.

## Approaches

1. **Enable wheel zoom directly (selected):** Set `scrollWheelZoom: true` on the Integration map. This matches the primary maps elsewhere and keeps the change local.
2. **Require a modifier key or explicit activation:** This reduces accidental zooming but differs from the established primary-map behavior and adds interaction complexity.
3. **Leave wheel zoom disabled:** This avoids intercepting page scroll over the map but does not meet the requested mouse control.

## Verification

Confirm by browser interaction that scrolling the wheel over the Integration map changes its zoom, dragging pans it, and scrolling outside the map still scrolls the page.
