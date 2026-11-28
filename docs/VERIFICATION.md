# Gauge verification record

Updated: 28 November 2026. Environment: Linux, 64-bit Python 3.12.14, PostgreSQL 17.12, PostGIS 3.5.2. Baseline verification was originally recorded on 15 November. These are checks of the supplied increment, not proof of calibrated real-world accuracy.

## Results

- Frontend: TypeScript no-emit check and Vite production build passed. Cesium is loaded in a separate map chunk; a large-map-chunk build warning remains.
- Domain, native import, generation adapter and runtime: 28 tests passed. Coverage includes baseline validation/engine behavior, native hydraulic round-trip, LPS/CFS conversions, storage, separate source namespaces, declared CRS, explicit schematic placement, absent catchment polygons, external-file rejection, unsupported objects, generator rain sanitization and isolated SWMM rejection of invalid references.
- Baseline real-service integration: 35 checks passed again using a fresh isolated PostgreSQL/PostGIS database, real HTTP API and separate PySWMM worker. No mock or browser-only persistence was used.
- Native/generation HTTP integration: 18 additional checks passed with real PostgreSQL/PostGIS and a separate hydraulic worker. Completion of the generation queue is exercised using explicitly synthetic contract input; it does not claim live Lahore generation.
- The baseline capacity PDF render was checked in the earlier handover; the current real-service suite also verifies a newly exported genuine PDF.
- Browser: current headless launch was blocked by this environment’s Unix-socket restriction. Authenticated import/generation screens have not been visually verified. Their production build and APIs passed; target-laptop visual checks remain.
- Windows scripts: included with Windows line endings; not executed on the target Windows laptop.
- Docker: Compose YAML parsed; image build/container startup not run because this execution environment has no Docker engine.

## Integration checks

- PostGIS health
- Registration
- Login
- Project creation and persistence
- Project rename persists
- Metric PostGIS study area
- Oversized study area rejection
- Invalid import produces blocking errors
- Invalid version cannot be accepted
- Valid import passes validation
- Warnings require acknowledgement
- Network acceptance
- Boundary frozen after accepted network
- Negative rainfall rejected
- Rainfall load saved
- Saved load reopens
- Volume converts to flow
- Project ownership isolation
- Network ownership isolation
- Admin access isolation
- Admin account listing
- Last active administrator protection
- Deactivation invalidates existing sessions
- Administrator can reactivate an account
- Five failed logins enforce account lockout
- CSRF enforcement
- Separate worker completes real SWMM rainfall run
- Run result contains genuine variable time series
- Continuity diagnostics retained
- Capacity PDF export
- Different saved loads produce different hydraulic outputs
- Cancellation never publishes partial success
- Project export retains versioned data
- Project deletion removes active access
- Logout revokes session

## Recorded hydraulic checks

The reference inputs are synthetic engineering fixtures, not measured municipal infrastructure.

- Rainfall case: peak modeled depth 0.314525 m; final flow-routing continuity error -0.903%.
- Junction inflow case: peak modeled depth 0.380664 m; final flow-routing continuity error -0.108%.
 - Deliberate overload case: 30,000 m³ over 15 minutes at J1, modeled for 30 minutes, generated an Overloaded verdict, positive overflow volume, first-overflow time and overloaded time samples.
- Different saved loads produced different genuine engine time series. Missing runoff continuity for a point-inflow-only run remains null.

## Not verified in this handover

External SMTP delivery, detailed terrain/building services, Windows/Docker execution, calibrated engineering defaults, 500-node/24-hour performance target, multi-user load/security assessment, production HTTPS hosting, and scheduled backup/restoration. Intervention, comparison and AI/ML services remain pending. Estimated generation has an implemented adapter and durable UI/API queue, with target-laptop acceptance and engineering review remain pending. The supplied Lahore output now passes isolated model review, persistence, acceptance and worker checks, as recorded below.

## Reproduce

Run the domain suite using the instructions in README.md. For integration, create a fresh isolated PostgreSQL/PostGIS test database, start the API and worker against it, set DATABASE_URL and GAUGE_ALLOW_TEST_MUTATIONS=1 explicitly, then run backend/tests/integration_check.py. This suite creates and mutates test-only accounts/projects.

## Native/generation integration evidence

The 18 additional HTTP checks cover Estimated acknowledgement; duplicate active jobs; queued/running cancellation; exclusive claim; attempt-token enforcement; no cancelled-success publication; lease expiry; stale-area invalidation; native upload/validation/acceptance/spatial persistence; native model execution through the real worker; canonical IDs and SI flow; generated draft review; retained Estimated labels; project-deletion cancellation; and internal-worker authentication. The lock-order fix was followed by another successful run of this suite.

## Actual generator probes

- SWMManywhere 0.2.4 completed its actual pipeline using upstream cached Andorra sources. The adapter resolved its node CRS and engine-checked the sanitized native model. Validation recorded 812 nodes, 786 links and 649 catchments and rejected 304 geometry/extent errors. This is generation/adapter evidence, not an accepted pilot or a Lahore dataset.
- A Lahore candidate bounding box `[74.273,31.469,74.279,31.474]` was attempted through the real provider path. NASADEM remote-raster access failed TLS certificate-chain validation in this environment. No successful Lahore model is claimed and TLS validation has not been disabled.
- Windows launcher and Docker build remain unexecuted. Compose/workflow YAML and Python compilation were checked locally; the GitHub-hosted Actions job must still run after pushing.

## Windows PROJ database conflict fix

A target-laptop generation attempt failed when Rasterio read `proj.db` from the separate PostgreSQL/PostGIS installation. Its database layout minor version was 2 while Rasterio required at least 6. Gauge now clears inherited `PROJ_DATA`, `PROJ_LIB`, `GDAL_DATA` and `GDAL_DRIVER_PATH` only inside its Windows Python processes when bundled wheel resources are detected. Each geospatial wheel can then find its own compatible resources. No global environment setting, PostgreSQL file, database record or dependency version is changed. Bootstrap runs before geospatial imports for API, CLI, workers and child generation.

Regression evidence: a real temporary PROJ database was downgraded to layout minor 2; a fresh Rasterio process reproduced the mismatch. The simulated Windows bootstrap branch then passed real EPSG:4326 to EPSG:32643 raster reprojection and a PyProj transform. The foreign database remained unchanged. A separate test confirmed Linux explicit resource configuration is preserved. The full Python suite now has 20 passing tests. These checks ran on Linux with Windows bootstrap selection simulated; native Windows generation retry remains required.

## Areas without OSM lane tags

The target-laptop job downloaded elevation, buildings and roads, then SWMManywhere 0.2.4 rejected the starting graph at `calculate_streetcover`. The downloaded Lahore OSM extract independently contained 43 road ways and no `lanes` tag. The upstream implementation already computes absent drive-road lane counts with `data.get("lanes",1)` (and 0 for other network types), but its declared input contract required a lane attribute somewhere in the graph. The adapter now scopes a correction of that contract to the generator call, retaining the geometry requirement and all actual source tags/calculations. It restores the original contract even when generation raises. Generated provenance/manifest explicitly records the estimated road-width/lane policy.

Three regression checks cover missing lanes versus an explicit one-lane calculation, retained geometry validation and observed two-lane values, and restoration after errors. Full suite: 23 passed. A separate actual SWMManywhere run with upstream cached Andorra data, all lane tags removed and an empty river graph completed generation; its 2,238-feature native output passed the SWMM input-engine check. That is adapter/generator evidence, not an accepted Lahore pilot or calibrated assessment. Native Windows retry remains to be completed.


## Supplied Lahore model: reviewed extent and native map-ring repair

The owner supplied generated output (`request.json`, `result.json`, original input and GeoParquet layers). It contains 219 nodes (178 storage, 41 outfalls), 178 conduits and 141 active catchments. All 41 hydraulic components contain an outfall. The former 47 disconnected-node reports were caused by map-coverage validation skipping adjacency insertion; adjacency now uses source endpoint references independently of map validation. Real disconnected components still block acceptance.

Eighteen self-touching native catchment rings become valid multipart polygons using conservative linework repair. Only valid Polygon/MultiPolygon results with relative area change at most 1e-8 are used. Ambiguous or collapsed rings still fail. Original SWMM text, declared hydraulic areas, pipe dimensions and source coordinates are retained. PostGIS storage and Cesium rendering now support multipart catchments, including holes. Existing database polygons are converted with ST_Multi by idempotent schema version 3.

The selected area is 316,104.709 m². The bounding rectangle covering both the original area and the complete model is 388,104.750 m². Preview is read-only. Applying it requires explicit owner acknowledgement and a current preview digest. An accepted baseline pins its project boundary. Applying the review creates no automatic acceptance; ordinary warning acknowledgement and acceptance still apply.

Results: 28 pure tests, 35 baseline service checks, 18 native/generation service checks, and 23 additional real PostgreSQL/API/worker checks passed. The last group used the supplied Lahore model and verified owner isolation, read-only preview, stale-digest rejection, acknowledgement, migration preserving existing areas/nulls, valid spatial persistence, immutable acceptance, audit history and a real worker simulation. A verification load of 25 mm/h for 15 minutes over a 30-minute simulation produced runoff continuity error 0.000% and routing continuity error 3.077%, within the configured 10% numerical limit. This rainfall is a verification scenario, not an observed Lahore event; numerical completion does not establish field accuracy. Target Windows screen review and operator acceptance remain to be performed. No regenerated or surveyed underground data is claimed.


## Frontend 0.4.2: readability

TypeScript checking and the Vite production build pass for the decluttered map, separate wide results chart, numeric axes/units, CSV export, selection and playback controls. No backend or database schema change is part of this update. Browser launch is still blocked in this environment; native Chromium launch also produced no working desktop window. Actual rendered desktop/mobile layout and interactive map/graph behavior are pending target-laptop review. Existing numerical test results apply to the unchanged solver, not to this unperformed visual acceptance. See HANDOVER_DEC10.md for the explicit laptop checks.
