# Design Document: Integration Service Overview Map

- **Date:** 2026-12-13
- **Topic:** Add an interactive Leaflet map to the Integration report
- **Target App:** `apps.integration`
- **Selected Approach:** Leaflet's built-in layer control, with one toggleable layer per service

## 1. Intent and Why

Add a map to `/integration/` so users can view the spatial context of available service data together, then toggle service layers to compare locations without leaving the report. The map uses the same database snapshot as the report and does not trigger external API requests.

## 2. Goals, Non-Goals, and Anti-Goals

### Goals

- Show candidate listings, labor company locations, villages, registry establishments, traffic sensors, telco towers, weather stations, fire stations, unique fire incidents, and hospital organizations.
- Group markers by service and let users show or hide each layer with Leaflet's standard layer control.
- Show a concise, service-appropriate popup when a marker is selected and fit the initial map bounds to available points.
- Keep unavailable/empty locations understandable instead of inventing coordinates.

### Non-Goals

- Do not map POS stores until they have verified coordinates; `PosStoreRecord` has no coordinates and the registry branch-number match does not prove store identity.
- Do not plot individual traffic, telco, or weather readings; represent those time-series at their sensor, tower, or station location.
- Do not map worker home coordinates, POS customer locations, hospital patients, or encounters.
- Do not add business scoring, external API calls, new dependencies, or new routes.

### Anti-Goals

- Do not imply that a sensor/tower is the storefront or that its readings are customer footfall.
- Do not expose registry owner names or personal/customer/patient details in map data or popups.
- Do not create a location from an unverified identifier match.

## 3. Approaches Considered

1. **Leaflet built-in layer control (selected):** Add one Leaflet layer group per mapped service, initially visible, with the native checkbox control. Reuses the existing Leaflet dependency and keeps filter state small.
2. **Custom Tailwind filter panel:** Add custom checkboxes, select-all/clear controls, and marker-name search. This offers more styling and filtering options but adds custom UI state and JavaScript that are not required for service-level filtering.

The built-in control was selected to deliver the requested per-service interactive filtering with less custom code. The user chose to omit POS markers until direct coordinates are verified.

## 4. Data and Privacy Boundaries

- Build map features from the existing `IntegrationSnapshot`; use only records with validated latitude/longitude.
- Show labor company locations only, never individual worker/home coordinates.
- Show hospital organization locations only; patient and encounter records remain excluded.
- Show one fire marker per unique event, deduplicated by the existing event-cluster identity.
- Show traffic, telco, and weather infrastructure locations once per sensor/tower/station, not one marker per observation.
- Omit the POS layer's store marker and display a short note that POS has no verified coordinate source.
- Use `json_script` for the map payload and build popup content with DOM nodes and `textContent` so untrusted values are never parsed as HTML.

## 5. UI and Implementation Notes

- Place the map near the top of the Integration page, after the method note and before source status/baseline tables.
- Reuse the Leaflet version and Esri tile layer already used by the Real Estate page.
- Use distinguishable service-specific marker styling and a Leaflet layer control; fit bounds to all available markers, with a sensible Ubon Ratchathani fallback when there are none.
- Keep map feature construction separate from the template and preserve the existing `/integration/` report context and behavior.

## 6. Verification

- Unit-test map feature construction for each supported service, POS omission, prohibited personal records, and fire-event deduplication.
- Test that the Integration page renders the map and service filter layers when data exists, and handles an empty map without errors.
- Run the focused Integration tests, the Integration/Villages suites, and `manage.py check`.
