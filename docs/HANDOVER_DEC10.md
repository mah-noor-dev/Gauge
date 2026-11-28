# Gauge: current implementation and continuation through 10 December

Updated 28 November 2026. Baseline: `f3c0f6d09a112d88113800d7aef2954b18391a04` from `mah-noor-dev/Gauge`. Work branch: `feature/dec10-core`.

This handover records implemented and verified work. It does not declare the whole 10 December milestone complete or assign an unsupported FYP completion percentage.

## Ownership

| Member | Primary ownership | Shared review |
| --- | --- | --- |
| Mah Noor | React/TypeScript/Cesium frontend, user journeys, AI and ML modules | API contracts, source labels, results interpretation, acceptance evidence |
| Ali Hassan | FastAPI, database/migrations, import/validation, SWMManywhere, SWMM worker and scenario/optimization backend | API contracts, numerical checks, integration and release |

The current increment spans both members' areas. The primary owner of each next task maintains its branch, verification notes and partner handover.

## Implemented in this increment

- Native self-contained SWMM `.inp` upload and engine validation. Supports junctions, storage, outfalls, circular pipes and rectangular open channels; retains supported source hydraulic sections rather than rebuilding them from map lengths.
- Declared source CRS transformation, explicit schematic display placement, six SWMM flow-unit conventions, foot/metre and rainfall unit conversion. Stable IDs retain separate SWMM namespaces.
- Storage-node inflow attachment and SI result conversion; native round-trip and actual engine comparisons. Missing catchment polygons remain absent while declared hydraulic areas are preserved.
- A distinct frontend **Network preparation** page with import/generation choices, source assumptions, CRS selection, warning review, acceptance, persistent generation history and cancellation.
- Generation database jobs, authenticated claim/progress/complete contracts, attempt tokens, heartbeat expiry, cancellation, stale-study-area rejection and manual draft acceptance. Project deletion cancels active generation.
- A pinned SWMManywhere 0.2.4 adapter and supervised child-process worker. Generator default file rainfall is removed explicitly; users must save a Gauge load. Source artifacts, original input and hashes are retained privately; generated assets remain **Estimated**.
- Additive schema version 2, native/Docker startup integration and a GitHub Actions workflow for pure tests, real database/API/worker integration and frontend build.

## Verification and limits

See `VERIFICATION.md` for exact counts and scope. Real PostgreSQL/PostGIS, HTTP and a separate hydraulic worker were used. The generation queue completion contract uses explicitly synthetic fixture output; it is not a live Lahore success claim.

An actual SWMManywhere run with upstream cached Andorra inputs completed. Conversion resolved the source CRS, engine-checked the generated model, and validated 812 nodes, 786 links and 649 catchments. Validation found 304 blocking geometry/extent errors against that cached study boundary. The model remains unsuitable for acceptance without resolving its extent. It is neither a Lahore dataset nor calibrated drainage data.

A small Lahore candidate bounding box `[74.273,31.469,74.279,31.474]` was attempted. The elevation download failed certificate-chain validation in this environment. No surveyed location name, real underground infrastructure or completed Lahore pilot is claimed. Certificate verification has not been disabled. Retry the provider path on the target machine with its proper trust configuration, retain diagnostics, and investigate provider errors before declaring generation ready.

Headless browser visual verification was blocked by the execution environment's Unix-socket restriction. Frontend type/build verification passed; authenticated visual checks remain to be done on the laptop. Windows startup and Docker image builds have not been executed here. Native import supports at most 1,500 nodes and 5,000 assets; GIS reconstruction remains limited to 500 nodes. These limits are not performance benchmark results.

## Immediate laptop continuation

1. Integrate the supplied branch into the existing repository; keep local `.env`, database and data directories private and intact. Inspect `git status` before switching branches.
2. Run `Start-Gauge.cmd`. Native mode now needs Python 3.12, Node.js 22+, PostgreSQL/PostGIS and Internet for the first generation dependency installation. Docker mode builds separate runtime and generation images.
3. Import `examples/reference_network.geojson` with its matching study area; review/accept and run the saved-load workflow. For `.inp`, use a genuine completed-run export or another permitted self-contained model and declare its actual CRS. A schematic model must use the explicit schematic option.
4. Inspect desktop and narrow-window layouts: source tabs, source units, validation errors, disabled acceptance, warning acknowledgement, generation history and cancellation. Record actual outcomes in the verification log.
5. Retry a compact Lahore area with the generation worker online. Retain source files/logs. Investigate extent and outfall diagnostics; do not silently clip the hydraulic model or invent an underground network. A draft with blocking errors must remain unaccepted.

## Remaining work to the 10 December checkpoint

Dates are work targets, not records of completion. Both members have stated 4–6 focused hours per day.

| Target | Ali | Mah Noor | Exit evidence |
| --- | --- | --- | --- |
| 29–30 Nov | Resolve target-machine downloads; verify actual source CRS, source extents and outfall placement on one small Lahore area | Exercise both input journeys on the laptop; fix actionable frontend issues | One app-created generation draft with usable source records, or an explicitly recorded provider blocker; one accepted supplied-model path |
| 1–2 Dec | Complete generation extent/outfall policy and engineering review; retry first area and inspect another candidate | Display source/quality and review diagnostics clearly; test interrupted/cancelled jobs | Two independent generated cases where source coverage permits; no fake completion or surveyed labels |
| 3–4 Dec | Agency-data acquisition review; inspect permitted municipal files; validate source units/datums and reconcile import limitations | Complete map inspection, validation/review and retained-selection behavior | Source inventory and actual imported record evidence, or documented unavailability; no invented data |
| 5–6 Dec | Exercise rainfall and storage/junction inflow on accepted native and generated models; review routing/runoff diagnostics | Exercise saved loads, run feedback and selected-element results on both paths | Stored successful real engine runs and different outputs for different saved loads |
| 7–8 Dec | Resolve failures; preserve source/run hashes and engine settings; check cancellation/restart behavior | End-to-end browser review of project, source, load, run, result and history journeys | Repeatable application workflow with clear failures and no partial-success publication |
| 9–10 Dec | Review capacity interpretation and exports; prepare the intervention/scenario persistence contract | Review chart/map/report consistency; define AI proposal schema and ML input/label plan without claiming trained models | Reproducible baseline assessment, verification log and agreed 11–20 Dec backlog |

Agency data may arrive late. Open-data estimated cases and permitted engineering reference models can validate software behavior; they cannot establish the accuracy of Lahore's actual underground system. The detailed data strategy is in `DATA_SOURCES.md`.

## Git collaboration

- `main` holds the reviewed working baseline. Start one branch per task from updated `main`: for example `feature/noor-network-review` or `feature/ali-lahore-generation`.
- Before work: `git switch main`, `git pull --ff-only`, then `git switch -c feature/your-task`. Keep unfinished changes on their existing branch before switching.
- Make focused commits and push your branch. Open a pull request with changed behavior, actual verification and known gaps. Partner review is useful, but does not replace engine/data validation.
- Merge only passing changes. Both members then update `main`. Do not concurrently edit a shared schema/API contract without agreeing the shape first.
- Noor owns `frontend/src/pages/NetworkPreparation.tsx`; Ali owns generation/import services. Shared components, `models.py` and API changes require coordinated edits. New pages should remain modular rather than increasing the main screen file.
- Keep `.env`, credentials, virtual environments, node modules, builds, generated source downloads, run artifacts and restricted municipal files out of Git. Include only small permitted fixtures with source/assumption notes.
- Update this handover and `IMPLEMENTATION_STATUS.md` in the same PR as material behavior changes. Do not mark planned work as done.

## After the baseline is stable

Persist intervention/scenario revisions, translate pipe-enlargement scenarios into real SWMM inputs, compare runs under the same load/solver, and retain lineage. Then implement validated AI proposals and grouped ML training/evaluation using simulator-produced labels. These modules remain pending; placeholders are not completed AI/ML functionality.

## Target-laptop update: Windows projection conflict

Windows startup, source screen and saved Lahore area (0.316 km²) were observed on the target laptop. The first generation job reached elevation reprojection and failed because it picked up the separate PostGIS installation's incompatible PROJ database. A process-local bootstrap fix is included with two regression checks; no PostgreSQL reinstall or global environment edit is needed. Apply the fix, restart Gauge, and submit a new generation attempt in the same saved project. The previous failed job remains in history. Native Windows retry and a complete accepted Lahore case are still pending.

## Target-laptop update: missing road lane tags

After the process-local projection workaround, the Lahore job downloaded elevation, buildings and streets and reached graph validation. It failed because no road carried a `lanes` tag. The adapter now allows SWMManywhere 0.2.4's existing missing-lane fallback while preserving geometry checks and recording the estimated assumption. No OSM observation is fabricated. The cached missing-lanes/empty-river regression pipeline completes; the user must retry the same saved Lahore area on Windows. “No water network found” is an upstream warning and does not by itself establish that generation is impossible or that no physical drain exists. Outfall assumptions still require review.

The download-free backport helper `scripts/apply_generation_fix.py` supports the existing 0.4 source layout. It backs up changed source under ignored `data/`, adds a scoped missing-lane contract correction and provenance note, and removes foreign geospatial data paths only from bundled-wheel Windows subprocesses launched by `scripts/start.py`. It can be pasted into Python through PowerShell when file downloads are unavailable. The parent shell and PostgreSQL files are not altered. It was checked against original commit 8b1bf34, repeated application and real streetcover execution, including cleanup on errors.


## Current laptop continuation: existing Lahore draft

Generation has now completed on the target Windows laptop. Its supplied model was checked with 219 nodes, 178 links and 141 catchments. Version 0.4.1 fixes false disconnection reports and repairs 18 equal-area self-touching map rings while preserving original hydraulic text. The complete source model extends beyond the saved 0.316 km² area; the owner-reviewed proposal covers 0.388 km². See the latest verification section for real API/database/worker results.

1. Stop Gauge, integrate this update and rebuild the frontend (`cd frontend`, `npm run build`, then return to the repository root). `Start-Gauge.cmd` runs the additive schema migration automatically. Keep `.env`, database and `data/` intact.
2. Open the existing project, **Network preparation → Generate estimated network → Review generated model**. Do not regenerate the downloaded model.
3. Choose **Review model extent**. Inspect the preview, source assumptions, 18 map-shape repairs and proposed 0.316 → 0.388 km² area. The original model assets are neither moved nor clipped.
4. If this extent is suitable for the project, tick the explicit area acknowledgement and choose **Apply reviewed extent**. The draft should have zero blocking errors.
5. Review the remaining estimated-data and hydraulic warnings, tick their acknowledgement, then choose **Accept network version**. Save a clearly labelled rainfall load and run a full capacity check.

Ali should next review estimated outfall locations, elevation/building coverage, source datum and the non-positive slope warnings before drawing engineering conclusions. Noor should record the target-laptop map/validation/restart screenshots. AI/ML and intervention work remains pending; do not describe this increment as completion of the full FYP.


## Frontend readability update: 0.4.2

The teal/white theme is retained. The map now starts with node labels and catchment fills hidden; labels are shown for selected assets, with optional close-up labels. It provides asset search/zoom, selection highlighting, a muted street basemap, fullscreen control and separated layer controls. Multipart catchments and map attribution remain supported. The map renderer uses the display pixel ratio instead of the previous browser-recommended pixel ratio.

Results now place the network map and element chart in separate wide sections. Four summary cards, time playback/reset/speed controls, a selected-asset inspector, depth references and numeric time axes improve readability. CSV downloads contain the actual plotted samples. Rainfall remains a step profile; engine samples use straight interpolation without smoothing. Historical results fetch their referenced network. Selecting a catchment opens its supported outlet response with an explanatory label.

Load inputs start with a 30-minute simulation and 15-minute rainfall duration; saved revisions retain their values. Basic duration/profile problems appear in minutes before saving. Backend validation and original solver/source data are unchanged. TypeScript/Vite production build passes. Automated browser launch and the available native desktop could not produce a working browser window in this environment, so desktop/mobile visual acceptance, map search/selection/fullscreen, playback and CSV click behavior still require the target laptop. Do not describe those interactions as visually verified.
