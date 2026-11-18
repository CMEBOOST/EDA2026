# Real Estate Page Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign `templates/realestate/realestate.html` into a modern Location Intelligence Dashboard with project brief, full overview map, responsive card grid with 10 detailed fields, and individual mini-maps using Tailwind CSS and Leaflet.js.

**Architecture:** Django template inheriting from `base.html`, consuming listings data dictionary from `apps.realestate.services.getData()`. Map visualization powered by Leaflet.js and Esri World Street Map tiles.

**Tech Stack:** Django Template Language, Tailwind CSS, Leaflet.js (v1.9.4), HTML5 / CSS3.

**Spec:** `docs/superpowers/specs/2026-11-18-realestate-redesign-design.md`

## Global Constraints

- Must follow the project's color palette (Corporate Navy, Slate, Soft Blue, Emerald/Gold accents).
- Must display all 10 listing fields: `id`, `title`, `rent`, `area`, `floor`, `width`, `parking`, `available_from`, `address`, `latitude`, `longitude`.
- Mini-maps must have `scrollWheelZoom: false` to avoid trapping user scroll.
- Responsive design: 1 column on mobile, 2 columns on tablet, 3 columns on large screens.
- Do not hardcode credentials or API keys into the template.

## Review Focus

1. **Missing coordinates:** If a listing lacks latitude/longitude, display a graceful fallback placeholder instead of breaking map initialization.
2. **Empty listings list:** If the scraper returns an empty list, show a friendly empty state card with a retry hint.
3. **Map container resizing:** Ensure `invalidateSize()` is invoked for all Leaflet map instances so tiles render completely without grey boxes.
4. **HTML/Script injection:** Use safe Django filter practices and `json_script` for transferring data to JavaScript.
5. **Mobile viewport responsiveness:** Ensure the overview map and cards fit within small viewports without horizontal overflow.

---

### Task 1: Verify and Ensure Listing Data Completeness in `apps/realestate/`

**Files:**
- Modify: `apps/realestate/views.py`
- Reference: `apps/realestate/services.py`

**Interfaces:**
- Consumes: `services.getData() -> list[dict]`
- Produces: `context = {"data": list[dict], "stats": dict}` for `realestate.html`

- [ ] **Step 1: Check listing fields returned by `services.getData()`**
Ensure `services.getData()` returns all required fields (`id`, `title`, `rent`, `area`, `floor`, `width`, `parking`, `available_from`, `address`, `latitude`, `longitude`).

- [ ] **Step 2: Update `apps/realestate/views.py` to optionally pass summary statistics or clean list**
Keep view clean and pass `data` cleanly to context.

- [ ] **Step 3: Verification**
Run: `uv run python -c "from apps.realestate.services import getData; d = getData(); print(len(d), list(d[0].keys()) if d else 'Empty')"`
Expected: Prints listing count (e.g. 7) and list of keys containing all 10 properties.

---

### Task 2: Implement Redesigned `templates/realestate/realestate.html`

**Files:**
- Modify: `templates/realestate/realestate.html`

**Interfaces:**
- Consumes: `data` (list of listing dicts from view context)
- Produces: Rendered HTML page with Tailwind CSS classes, Leaflet overview map, and card grid with mini-maps.

- [ ] **Step 1: Implement Section 1 - Project Brief & Header**
Add breadcrumbs, title, and a structured problem description box (Group 4, imported & premium goods shop, 2km target customer criteria with labor + villages formula).

- [ ] **Step 2: Implement Quick Stats Bar**
Add a stat bar showing total listings count (7), price range, and area range.

- [ ] **Step 3: Implement Section 2 - Overview Map**
Create `#overview-map` container (height: 480px) with custom styled border, shadow, and legend.

- [ ] **Step 4: Implement Section 3 - Responsive Card Grid**
Create responsive grid (`grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6`) rendering each listing with:
- Top bar: ID badge and available date badge.
- Title and monthly rent in highlighted styling.
- 2-column spec table: area, floor, width, parking, coordinates, address.

- [ ] **Step 5: Implement Section 4 - Mini-map & External Link**
Inside each card, add mini-map container `#mini-map-{{ listing.id }}` with height ~190px and an external Google Maps link button.

- [ ] **Step 6: Implement Leaflet JavaScript Initialization**
Add robust script to:
- Render overview map centered on Ubon Ratchathani coordinates `[15.1931, 104.8673]`.
- Add pins for all valid coordinates with popup info.
- Fit overview map bounds when pins exist.
- Loop and initialize mini-map for each card with pin and popup.
- Trigger `invalidateSize()` after DOM load.

---

### Task 3: Verification and Visual Quality Check

**Files:**
- Test: Template syntax check and server response

- [ ] **Step 1: Check template syntax and Django check**
Run: `uv run python manage.py check`
Expected: System check identified no issues (0 silenced).

- [ ] **Step 2: Verify HTML response renders properly**
Run: `uv run python manage.py test` or test view rendering via Django test client.
Expected: HTTP 200 OK and all section markers present in response.

- [ ] **Step 3: Commit changes**
Run:
```bash
git add templates/realestate/realestate.html apps/realestate/views.py docs/superpowers/
git commit -m "feat(realestate): redesign listings page with Tailwind CSS and Leaflet dashboard"
```
