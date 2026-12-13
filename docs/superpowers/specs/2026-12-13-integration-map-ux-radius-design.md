# Design: Integration Map UX, Mobile Navigation, and 2 km Radius Layer

## Intent

Make the Integration map easier to understand and operate, especially on narrow screens, and visually show the existing 2 km location-analysis radius around rental candidates.

Browser inspection found the shared page shell prevents this from working on a phone: its fixed 16rem sidebar and `ml-64` main offset leave only a narrow strip for page content. The approved mobile UX therefore includes a responsive shared navigation shell as a prerequisite, not just map-specific controls.

## Goals

- Replace the cramped Leaflet service checkbox control with a responsive Tailwind filter panel.
- Keep independent on/off controls for all service layers, with a clear legend and marker counts.
- Draw a 2 km circle around each of the seven rental locations in a separate, independently toggleable layer; show this layer by default.
- Keep service markers visible regardless of whether they fall inside or outside a 2 km circle. The radius is a visual reference, not a distance-based data filter.
- On screens below Tailwind's `lg` breakpoint, let the shared page content use the full viewport and provide an accessible, toggleable navigation drawer; preserve the existing desktop sidebar layout.
- Preserve safe popup rendering, current marker data and privacy boundaries.

## Non-Goals

- Do not recalculate business evidence or change the report's existing 2 km baseline.
- Do not add a radius slider, custom distance values, or hide out-of-radius markers.
- Do not add map libraries, routes, or data sources.
- Do not change which services or records are represented on the map.
- Do not redesign desktop navigation or add a new navigation hierarchy.

## Approaches

1. **Keep the Leaflet layer control and restyle it:** smallest code change, but retains limited layout flexibility and is less usable with nine service options on mobile.
2. **Responsive Tailwind filter panel (selected):** place service checkboxes, color legend/counts, and a separate radius-layer toggle alongside or above the map. This uses the existing Tailwind and Leaflet layers, makes the nine service options easier to scan, and works better on small screens.

For the shared shell, the mobile drawer is selected over keeping the fixed sidebar on phones: the current sidebar plus main offset was measured to leave only 37 px for the map after the flex item shrinks.

## Behavior and UI

- Display a responsive map section with a control panel that stacks above the map on narrow viewports.
- Each service control toggles only its corresponding marker layer. Include select-all and clear-all actions and show the total marker count per service.
- A separate “รัศมี 2 กม. รอบทำเลห้องเช่า” toggle controls seven 2,000 m circles, centered on the rental listing coordinates. It is enabled initially.
- Include concise text explaining that circles show distance only; they do not filter out markers or imply an analysis result.
- Preserve the current initial map bounds, empty state, marker popups, no-POS note, and DOM `textContent` popup construction.
- Keep controls keyboard-operable with visible labels and focus states; ensure the map remains usable on mobile.
- Below Tailwind's `lg` breakpoint, hide the sidebar off-canvas and show a menu button in the full-width top navigation. Opening the button reveals the existing sidebar links with a backdrop; closing via Escape, backdrop, or a link restores focus to the menu button where navigation does not replace the page.
- At `lg` and above, keep the current fixed desktop sidebar and hide the mobile menu button.
- Prevent the flex content wrapper from sizing wider than the viewport and remove the desktop sidebar offset from `main` on mobile.

## Verification

- Add focused tests for the seven radius centers / 2,000 m value and preservation of independent service markers.
- Update view tests for the responsive controls, per-service counts, all/clear behavior hooks, and radius overlay.
- Test the shared page shell's mobile navigation hooks; browser-check drawer open/close, keyboard/backdrop behavior, full-width map at a 390 px viewport, service toggles, radius toggle, and popups.
