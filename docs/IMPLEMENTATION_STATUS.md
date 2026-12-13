# Gauge requirement status

Status records this handover rather than the eventual product. Working means an implemented path exists; partial identifies reduced supported input or output scope. Verification detail is recorded separately. A completion percentage depends on the examination rubric, not the number of screen routes.

| SRS ID | Status | Implemented scope or remaining work |
| --- | --- | --- |
| FR-01 | Working; email configuration required | Registration, login/logout, Argon2, expiring hashed sessions and five-attempt lockout. Reset tokens and SMTP delivery path exist; external SMTP delivery is unverified. |
| FR-02 | Working | Current-role checks, owner-scoped projects, admin account listing/role/status changes and last-active-admin protection. |
| FR-03 | Working | Create, rename, open, soft-delete and audit projects. |
| FR-04 | Partial | Cesium 2D/3D ellipsoid, street imagery, boundary, assets, catchment and result visibility. High-resolution terrain/buildings and non-WebGL fallback remain. |
| FR-05 | Working within supported CRS | Polygon draw/upload; EPSG:4326; persisted geometry; PostGIS geography area and 5 km² limit. |
| FR-06 | Partial | CSV/GeoJSON import/mapping plus native SWMM input with explicit CRS/schematic placement, SI/US unit conversion and original hydraulic sections retained. GeoPackage and non-SWMM CRS conversion remain. |
| FR-07 | Working for supported formats | Required values, IDs, dimensions, units, geometry, boundary coverage, endpoint agreement, downhill gravity slope, outlet reachability, blocking errors and warnings. |
| FR-08 | Partial; supplied Lahore output verified | Separate SWMManywhere worker, durable job queue/leases/cancellation, private source artifacts/hashes, Estimated drafts and manual acceptance. Target Windows generation produced a supplied Lahore model. Explicit extent review and conservative map-ring repair pass isolated real database/acceptance/worker checks for that output. Target-laptop acceptance, a second usable Lahore pilot and engineering review remain. |
| FR-09 | Partial | Imported provenance, source notes, content hashes, immutable numbered accepted networks and separate spatial assets. Generated assets retain Estimated labels and generator/input hashes; edited-scenario lineage remains. |
| FR-10 | Working | Constant rainfall, editable step profile, CSV, units, graph and immutable saved load. |
| FR-11 | Partial | Junction/storage volume/duration and flow profile, target validation and conversion. Channel attachment remains. |
| FR-12 | Working | Reject negatives, missing/wrong units, invalid targets, duplicate/unordered times and out-of-range durations. |
| FR-13 | Working baseline subset | Real separate PySWMM worker; durable queue/lease/heartbeat; frozen manifest; cancellation; failed-run handling; final diagnostics. Supported translator subset is documented below. |
| FR-14 | Partial | Node/link status, solver-step integrated flooding volume/duration, first observed flooding and peak depth/flow times. Initial classification/diagnostic thresholds require engineering review; wider solver elements remain. |
| FR-15 | Working baseline subset | Worst observed element verdict, overflow point count and total integrated overflow volume. |
| FR-16 | Working baseline subset | Stored depth/flow series, selected-element charts, units and status map on the run's network. |
| FR-17 | Partial | Play/pause/seek and sampled network status. Rainfall effects and explicit accumulation visuals remain; no 2D flood-surface solver is claimed. |
| FR-18 | Working (backend) | Named scenario from an accepted baseline; immutable revisions; each change builds a separate effective network (`status='SCENARIO'`, `parent_version_id`), baseline digest unchanged (BR-1). Scenario run uses the effective network with a load pinned to the baseline (BR-7). Scenarios screen lists scenarios, revisions, runs and lets a scenario run with a baseline load. |
| FR-19 | Working (backend, 5 types) | Pipe enlarge, new pipe, storage tank, permeable surface and partial blockage translate into real SWMM input for GIS and native models; catalogue limits, connection points and downhill slope (new pipe) enforced; full network revalidation, native engine check. Preview/apply/remove with 409 on stale revision. Canal, detention basin and rain garden remain. Scenarios screen renders the form from the catalogue, picks targets on the map, previews, applies and removes. |
| FR-20 | Working (backend) | Upstream/downstream nodes, links and catchments by directed connectivity, labelled connectivity-only. Preview highlights changed, upstream and downstream assets on the map. |
| FR-21 | Working (backend) | Baseline vs up to 4 scenario runs; refuses mismatched baseline, load, policy or non-successful runs with listed reasons (BR-7); network-wide deltas, per-asset better/worse/unchanged/new, cost or Unavailable; saved with input hashes. Compare screen: baseline + up to 4 scenario runs, reasons when refused, network-wide table, per-asset outcome map and table, saved comparisons, PDF download. |
| FR-22 | Working (backend) | Comparison PDF: shared inputs and hashes, network-wide table, interventions, changed assets, method/limits, reproducibility. Saved inputs/results, run history, audit activity, JSON project export and capacity PDF as before. |
| FR-23 | Working | Plain-language request → one permitted catalogue action via an OpenAI-compatible LLM (default Groq, `GAUGE_LLM_*`). Strict parsing; missing target → question; unsupported → decline listing supported actions; proposal re-validated by the scenario engine. Canal not supported (catalogue). |
| FR-24 | Working | Proposal shown with parameters (defaults flagged), affected assets highlighted on the map, cost; applied only on Confirm (BR-4) as a new revision; stale-revision guard; commands and confirmations audited. |
| FR-25 | Working | Explanation from one run's stored values only, citing the run; every number in the AI answer is checked against those values, otherwise a factual summary from stored values is shown. |
| FR-26 | Pending | Grouped training/evaluation, artifact registry and approved ML inference. UI correctly displays unavailable model. |
| FR-27 | Partial | Versioned, immutable catalogue (`catalogue_versions`, `catalogue_items`); seed v1 published by `init-db` with no unit costs (shown as unavailable, never 0); `GET /api/v1/catalogue/current`; Admin-only `POST /api/v1/admin/catalogue` publishes a new version and rejects a priced item without a source reference. Admin screen remains. |

## Solver contract in this increment

- SWMM engine 5.2.4 through PySWMM 2.1.0 in the recorded test runtime. Locked backend direct dependencies are in `backend/requirements.txt`.
- Supported: junctions, free outfalls, circular pipes, rectangular open channels, zero conduit offsets, Horton subcatchments, constant/time-varying rainfall and junction inflows. Native input additionally supports storage, source conduit offsets, original outfall conditions and original supported hydrology. LID, pumps, weirs, orifices, groundwater, water quality and other unsupported nonempty sections are rejected.
- CSV/GeoJSON dimensions are metres and their geographic interchange is EPSG:4326. Native SWMM imports infer metre/foot and six flow-unit conventions from FLOW_UNITS; source coordinates are transformed using the declared EPSG or explicitly placed schematically for display only. Lengths use WGS84 geodesic distance; study-area enforcement uses PostGIS geography. A consistent vertical datum is supplied by the data owner, not inferred from road geometry.
- Catchment assumptions: 25% zero-depression impervious area; runoff routed to OUTLET; 100% routing fraction. Outfalls are free. These are explicitly retained in the manifest and require review before real engineering use.
- Left-constant load policy with whole-second input timestamps/durations; subsecond inputs are rejected. Inflow transitions are encoded over one second because SWMM linearly interpolates its inflow time series. Rainfall gage recording is one second; this can cause SWMM to reduce routing/wet-weather steps, and the engine warning is retained.
- Flooding volume uses positive node flooding rate multiplied by each actual adaptive solver interval (right-endpoint integration). First overflow and peak timings therefore have solver-step resolution; time-series visualization is sampled approximately once per minute.
- Junction surcharge uses the highest connected section crown at zero offsets; normalized node depth uses modeled maximum depth. Near-capacity starts at 90%; flooding/surcharge takes precedence. These interpretation rules are versioned initial policies, not calibrated engineering thresholds.
- Final report continuity diagnostics are read after the engine closes. Missing runoff diagnostics remain null for point-inflow-only cases; missing routing diagnostics reject the run. Absolute continuity error above 10% rejects the run under the initial policy.
- Per-run limits: 500 nodes for reconstructed GIS models; 1,500 nodes and 5,000 total assets for native imports; 24-hour modeled duration, 180 seconds wall time. These are execution bounds, not a passed 500-node/24-hour performance benchmark.
- A successful run publishes result series, metrics, generated `.inp`, `.rpt`, engine version, input hashes and output checksum. A cancelled/failed attempt has no published result.

## Architecture and operational status

The API owns durable records and private artifacts. The separate worker claims jobs through authenticated internal HTTP, sends heartbeats and uses attempt tokens for atomic completion. PostgreSQL/PostGIS is required. The schema bootstrap records versions 1, 2 and 3; explicit SQL is included in `db/001_initial.sql` and additive `db/002_generation.sql` and `db/003_catchment_multipolygons.sql`. Alembic-based future migrations are not implemented.

The local launcher serves the built React application and API from one origin. Native scripts and Docker Compose definitions are provided. Internet HTTPS deployment, scheduled backups, restoration rehearsal, multi-user load tests and production hardening are pending. Windows launcher behavior and the Docker image must be exercised on the target laptop; the recorded execution environment is Linux without a Docker engine.

## 28 November 2026 increment

The existing baseline was read from Git commit `f3c0f6d09a112d88113800d7aef2954b18391a04`. The new implementation is isolated on `feature/dec10-core`. This is a verified implementation increment toward the 10 December target, not a statement that every task through that date or 70% of the FYP is complete. See `HANDOVER_DEC10.md` for ownership, outstanding blockers and next work.

Native models are also checked by SWMM in an isolated process before a validation draft is created. Source catchment geometry may be absent; the hydraulic area remains intact and no map polygon is invented. Native model namespaces are retained through stable Gauge asset IDs. Generated model acceptance uses the same validation/acceptance path and never silently clips outfalls or accepts geometry outside the saved area.

## 12 December 2026 increment (feature/ali-scenario-db)

- Schema version 4 (`db/004_scenarios.sql`; applied automatically by `init-db`): scenario, scenario revision, catalogue and comparison tables; `network_versions.parent_version_id/origin`; `simulation_runs.scenario_revision_id/baseline_version_id`. Additive only; existing records keep `origin='import'`.
- Intervention catalogue seed v1 and read/publish API (see `docs/API_SCENARIOS.md`).
- GIS import/validation supports `storage` nodes (`storage_area_m2`, prismatic FUNCTIONAL curve); `build_input` writes `[STORAGE]`.
- Network list excludes scenario effective networks so they never appear as baselines.
- Verification: pure tests 31 pass (1 pre-existing failure needs the optional generation dependency `geopandas`); real PostGIS: v3 database populated by the previous release upgraded to v4 in place, `init-db` idempotent (no second seed), fresh v4 database passes all 35 HTTP/worker integration checks; catalogue endpoints checked over HTTP (user read, non-admin publish 403, unsourced price 422, admin publish 201).

## 12 December 2026 increment (feature/ali-scenario-engine)

- `app/scenario.py`: pure translators (GIS + native SWMM), deterministic replay, cost snapshot per intervention (unavailable while catalogue costs are empty), affected components.
- Routes: scenario create/list/get/delete, intervention preview/apply/remove, affected components; `POST /runs` accepts `scenario_revision_id`. Contract in `docs/API_SCENARIOS.md`.
- Verification: 43 pure tests pass (same single pre-existing `geopandas` failure), including real SWMM runs showing enlargement, storage and a new relief pipe lower overflow and blockage raises it; native SWMM text edits verified. On real PostGIS + API + worker: 21 new scenario integration checks and the existing 35 checks pass. CI now runs `tests/scenario_integration_check.py`.

## 12 December 2026 increment (feature/ali-comparison)

- `app/comparison.py` (rules, per-asset outcome, PDF) and comparison routes; contract in `docs/API_SCENARIOS.md`.
- Verification: 52 pure tests pass (same single pre-existing `geopandas` failure), incl. real SWMM runs where enlargement compares better and blockage worse at J1. On real PostGIS + API + worker: 29 scenario/comparison integration checks and the existing 35 checks pass; PDF rendered and inspected.
- Finding from the reference network: enlarging P1 cuts total overflow by about 46% under the 1,000 m³ test inflow but moves overflow to J2 (Within → Overloaded). The comparison makes this visible per asset.

## 12 December 2026 increment (feature/ali-scenario-screens)

- New pages `frontend/src/pages/Scenarios.tsx` (route `#interventions`, nav "Scenarios") and `frontend/src/pages/ScenarioCompare.tsx` (route `#compare`), styles in `styles/scenarios.css`; old placeholder editor/comparison removed from `main.tsx`.
- `MapView` accepts an optional `palette` for non-capacity colouring (changed/proposed/upstream/downstream; better/worse/new). `api.ts` surfaces `detail.reasons` from 409 responses.
- Verified: `npm run build` (TypeScript) passes; pages exercised in a headless browser against real API, PostGIS and worker (create, preview, apply, run, compare, saved comparison, PDF link).

## 12 December 2026 increment (feature/ali-ai-assistant)

- `app/assistant.py`, assistant/explain routes, `pages/Assistant.tsx`; confirmation dialogs for deleting a scenario or removing an intervention.
- Configure: `GAUGE_LLM_API_KEY` (Groq key) in `.env`; optional `GAUGE_LLM_MODEL` (default `openai/gpt-oss-120b`) and `GAUGE_LLM_BASE_URL`. Without a key the assistant reports "not configured" and everything else works (UC-10 E3).
- Verification: 59 pure tests pass (same single pre-existing `geopandas` failure); 13 assistant integration checks against a local stand-in model (`tests/fake_llm.py`) plus the 29 scenario and 35 existing checks on real PostGIS + worker; page exercised in a headless browser. A real Groq call must be checked on a machine with internet access.

## 13 December 2026 increment (feature/ali-3d-city)

- 3D map mode: with `GAUGE_CESIUM_ION_TOKEN` set, Cesium World Terrain, Cesium OSM Buildings and Cesium ion aerial imagery load on the first switch to 3D; the token is served through `/api/v1/capabilities`, never committed.
- Network in 3D: pipes as tubes at their modelled depth below the sampled street level (node depth minus offsets; drawn ×1.6 thicker for legibility), manholes as shafts, storage nodes as tanks; colours follow capacity status or scenario palettes. "See-through ground (X-ray)", buildings and satellite toggles in Layers; camera flies to an oblique city view.
- Google Photorealistic 3D Tiles (through the same Cesium ion token) as the default 3D city where Google has coverage; the network is then drawn on the street surface, and the X-ray underground view applies to the OSM/terrain mode.
- "Go to place" on every map: coordinates (e.g. `31.4719, 74.4595`) work without a token; place names use the Google geocoder through Cesium ion (the geocoder permitted with Google tiles).
- Without a token the 3D view stays flat and says so. Verified in a headless browser without a token (tubes and shafts render below ground); terrain/buildings need a machine with internet access to Cesium ion.
- Results playback effects ("Rain & water" toggle, on by default): screen-space rain whose density follows the load's rainfall at the playback time; overflow ponds at flooding nodes sized from the simulated cumulative overflow volume (assumes ~0.1 m depth, labelled a visual aid, not a flood-extent map); in 3D, a water jet at each node while it is overflowing. Verified in a headless browser on a 120 mm/h storm run.
- Network generation in Docker: generation image installs `libexpat1` (rasterio import failed). Building footprints: Overture download now has explicit S3 timeouts, and on a network failure falls back to OpenStreetMap footprints for the same box (`GAUGE_BUILDING_SOURCE=auto|overture|osm`); the source used is recorded in the generation manifest.
