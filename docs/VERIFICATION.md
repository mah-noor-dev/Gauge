# Gauge verification record

Date: 15 November 2026. Environment: Linux, 64-bit Python 3.12, PostgreSQL 17.11, PostGIS 3.5.2. These are checks of the supplied increment, not proof of calibrated real-world accuracy.

## Results

- Frontend: TypeScript no-emit check and Vite production build passed. Cesium is loaded in a separate map chunk; a large-map-chunk build warning remains.
- Domain and numerical adapter: 7 tests passed, including invalid geometry, import errors, units, profile ordering/integration, subsecond rejection and actual overloaded SWMM behavior.
- Real-service integration: 35 checks passed using a fresh isolated PostgreSQL/PostGIS database, real HTTP API and separate PySWMM worker. No mock or browser-only persistence was used.
- The generated two-page capacity PDF was rendered and visually checked after font and table-wrap corrections.
- Browser: sign-in layout and registration-form transition inspected on desktop. Authenticated dashboard/map/result screens were not visually exercised in the browser; their APIs and numerical workflow were exercised through the integration suite.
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

External SMTP delivery, detailed terrain/building services, Windows/Docker execution, calibrated engineering defaults, 500-node/24-hour performance target, multi-user load/security assessment, production HTTPS hosting, and scheduled backup/restoration. Intervention, comparison, estimated-generation and AI/ML services remain pending as recorded in the requirement matrix.

## Reproduce

Run the domain suite using the instructions in README.md. For integration, create a fresh isolated PostgreSQL/PostGIS test database, start the API and worker against it, set DATABASE_URL and GAUGE_ALLOW_TEST_MUTATIONS=1 explicitly, then run backend/tests/integration_check.py. This suite creates and mutates test-only accounts/projects.
