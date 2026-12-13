# Integration Service Overview Map Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Leaflet overview map to `/integration/` with interactive per-service layer filters and safe popups for geospatial records already in the integration snapshot.

**Architecture:** Build a typed list of map markers from the existing `IntegrationSnapshot`, excluding records without verified coordinates or outside privacy boundaries. Pass the marker payload from the Integration view to the template with Django's `json_script`; render one Leaflet layer group per service and use Leaflet's built-in layer control.

**Tech Stack:** Python, Django, Pydantic, Django templates, Leaflet 1.9.4 already used in the project; no new dependencies.

**Spec:** [2026-12-13-integration-leaflet-map-design.md](../specs/2026-12-13-integration-leaflet-map-design.md)

## Global Constraints

- Read the existing database snapshot only; do not make external API calls.
- Map only records with validated coordinates: listings, labor companies, villages, registry establishments, traffic sensors, telco towers, weather stations, fire stations/incidents, and hospital organizations.
- Do not map POS until verified coordinates exist; the registry branch-number match does not prove store identity.
- Represent time-series data at its sensor, tower, or station location; do not create one marker per reading.
- Do not map worker-home coordinates, POS customer locations, hospital patients, or encounters.
- Deduplicate fire incidents by the existing event-cluster identity.
- Do not expose registry owner names or personal/customer/patient details in marker payloads or popups.
- Reuse Leaflet 1.9.4 and the existing Esri tile layer; add no dependencies or routes.

## Review Focus

- **Missing/empty location data:** Show an informative empty-map state and avoid JavaScript errors when no marker coordinates are available. Pin this in Task 2's empty-map view test.
- **High-volume time series:** Emit one marker per sensor/tower/station regardless of reading count. Pin this in Task 1's time-series marker-count test.
- **Duplicate fire reports:** Emit one feature per unique incident cluster. Pin this in Task 1's duplicate-incident test.
- **Private and untrusted fields:** Exclude owner names and personal records; serialize safely and render popup values as text, never HTML. Pin payload redaction in Task 1, JSON-script encoding in Task 2, and popup text behavior in the browser smoke check.
- **Unverified POS location:** Emit no POS marker and show why the service is omitted. Pin this in Task 1's POS exclusion test and Task 2's page test.

---

### Task 1: Build typed service map markers

**Files:**
- Modify: `apps/integration/schemas.py`
- Modify: `apps/integration/analysis.py`
- Test: `apps/integration/tests.py`

**Interfaces:**
- Produces `IntegrationMapMarker` with fields `service: ServiceName`, `feature_id: str`, `label: str`, `latitude: float`, `longitude: float`, and `popup_details: list[tuple[str, str]]`.
- Produces `build_map_markers(snapshot: IntegrationSnapshot) -> list[IntegrationMapMarker]`, returned in stable `(service, feature_id)` order.

- [x] **Step 1: Write failing `LocationMapFeatureTests`**

Add focused tests named:
- `test_build_map_markers_includes_supported_service_locations`
- `test_build_map_markers_uses_infrastructure_locations_not_readings`
- `test_build_map_markers_deduplicates_fire_incidents`
- `test_build_map_markers_omits_pos_and_personal_details`

Assert one or more markers for each coordinate-bearing service, none for POS, one per sensor/tower/station despite multiple readings, one per unique fire cluster, company-location coordinates (not worker-home coordinates), and absence of owner/customer/patient/encounter data from marker labels/details.

- [x] **Step 2: Run the focused tests and verify they fail**

Run: `uv run python manage.py test apps.integration.tests.LocationMapFeatureTests -v 2`
Expected: FAIL because the marker schema and builder do not exist yet.

- [x] **Step 3: Implement the schema and `build_map_markers`**

Construct markers only from the snapshot's coordinate-bearing records. Use company coordinates, emit fire incidents once per `cluster_primary_id`, omit POS and all personal-level records, and include only concise popup fields that do not contain owner or person identifiers.

- [x] **Step 4: Run the focused tests and verify they pass**

Run: `uv run python manage.py test apps.integration.tests.LocationMapFeatureTests -v 2`
Expected: PASS for all map-marker tests.

- [x] **Step 5: Commit the map-marker builder**

```bash
git add apps/integration/schemas.py apps/integration/analysis.py apps/integration/tests.py
git commit -m "feat: build integration map markers" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

### Task 2: Render the interactive map on the Integration page

**Files:**
- Modify: `apps/integration/views.py`
- Modify: `templates/integration/integration.html`
- Modify: `apps/integration/tests.py`
- Modify: `README.md`
- Create: `docs/superpowers/specs/2026-12-13-integration-leaflet-map-design.md`
- Create: `docs/superpowers/plans/2026-12-13-integration-leaflet-map.md`

**Interfaces:**
- The view loads `IntegrationSnapshot` once, builds both the existing report and marker payload, and passes serialized marker dictionaries as `map_markers`.
- The template uses element ID `integration-map` and JSON script ID `integration-map-data`; Leaflet layer names use the `service` field.

- [x] **Step 1: Write failing Integration view tests**

Add tests named:
- `test_view_renders_map_markers_and_service_layer_control`
- `test_view_renders_empty_map_state_without_locations`
- `test_view_serializes_popup_values_with_json_script`

Assert the map container, per-service filter control, no POS marker, and an informative no-location state for an empty snapshot. For the JSON-script test, use a marker label containing markup-like text and assert that raw markup does not appear in the response payload.

- [x] **Step 2: Run the focused tests and verify they fail**

Run: `uv run python manage.py test apps.integration.tests.IntegrationViewTests.test_view_renders_map_markers_and_service_layer_control apps.integration.tests.IntegrationViewTests.test_view_renders_empty_map_state_without_locations apps.integration.tests.IntegrationViewTests.test_view_serializes_popup_values_with_json_script -v 2`
Expected: FAIL because the view and template do not yet provide the map.

- [x] **Step 3: Add the marker payload and Leaflet layer control**

Load the snapshot once in the view and use it for both the report and `build_map_markers`. Serialize markers with `model_dump(mode="json")`. Add a map section before the source-status table, use `json_script`, create initially visible service-colored layer groups, add `L.control.layers`, fit bounds to available points, and use a Ubon Ratchathani fallback when empty. Build popup content from DOM nodes using `textContent`; do not interpolate source values into HTML. Display a note that POS is omitted because it lacks verified coordinates.

- [x] **Step 4: Document the Integration map**

Update the `/integration/` README row and scope notes to describe the service filters, mapped locations, and POS coordinate limitation.

- [x] **Step 5: Run focused and full verification**

Run:
- `uv run python manage.py test apps.integration.tests.IntegrationViewTests -v 2`
- `uv run python manage.py test apps.integration.tests apps.villages.tests -v 1`
- `uv run python manage.py check`
- `git diff --check`

Expected: All tests and checks pass. In a browser, verify the map initializes, toggling a service layer hides/shows its markers, markup-like popup values render as text without creating elements, and the empty state is usable.

- [x] **Step 6: Commit the Integration map**

```bash
git add apps/integration/views.py templates/integration/integration.html apps/integration/tests.py README.md
git add -f docs/superpowers/specs/2026-12-13-integration-leaflet-map-design.md docs/superpowers/plans/2026-12-13-integration-leaflet-map.md
git commit -m "feat: add interactive integration map" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```
