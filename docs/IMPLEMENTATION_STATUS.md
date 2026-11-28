# Gauge requirement status

Status records this handover rather than the eventual product. Working means an implemented path exists; partial identifies reduced supported input or output scope. Verification detail is recorded separately. A completion percentage depends on the examination rubric, not the number of screen routes.

| SRS ID | Status | Implemented scope or remaining work |
| --- | --- | --- |
| FR-01 | Working; email configuration required | Registration, login/logout, Argon2, expiring hashed sessions and five-attempt lockout. Reset tokens and SMTP delivery path exist; external SMTP delivery is unverified. |
| FR-02 | Working | Current-role checks, owner-scoped projects, admin account listing/role/status changes and last-active-admin protection. |
| FR-03 | Working | Create, rename, open, soft-delete and audit projects. |
| FR-04 | Partial | Cesium 2D/3D ellipsoid, street imagery, boundary, assets, catchment and result visibility. High-resolution terrain/buildings and non-WebGL fallback remain. |
| FR-05 | Working within supported CRS | Polygon draw/upload; EPSG:4326; persisted geometry; PostGIS geography area and 5 km² limit. |
| FR-06 | Partial | CSV and GeoJSON import/mapping. GeoPackage, SWMM input import, additional CRS and unit conversions remain. |
| FR-07 | Working for supported formats | Required values, IDs, dimensions, units, geometry, boundary coverage, endpoint agreement, downhill gravity slope, outlet reachability, blocking errors and warnings. |
| FR-08 | Pending | Road/DEM/land-cover acquisition, estimated drainage generation and associated rule review. |
| FR-09 | Partial | Imported provenance, source notes, content hashes, immutable numbered accepted networks and separate spatial assets. Estimated/user-edited asset lineage awaits those services. |
| FR-10 | Working | Constant rainfall, editable step profile, CSV, units, graph and immutable saved load. |
| FR-11 | Partial | Junction volume/duration and flow profile, target validation and conversion. Channel attachment remains. |
| FR-12 | Working | Reject negatives, missing/wrong units, invalid targets, duplicate/unordered times and out-of-range durations. |
| FR-13 | Working baseline subset | Real separate PySWMM worker; durable queue/lease/heartbeat; frozen manifest; cancellation; failed-run handling; final diagnostics. Supported translator subset is documented below. |
| FR-14 | Partial | Node/link status, solver-step integrated flooding volume/duration, first observed flooding and peak depth/flow times. Initial classification/diagnostic thresholds require engineering review; wider solver elements remain. |
| FR-15 | Working baseline subset | Worst observed element verdict, overflow point count and total integrated overflow volume. |
| FR-16 | Working baseline subset | Stored depth/flow series, selected-element charts, units and status map on the run's network. |
| FR-17 | Partial | Play/pause/seek and sampled network status. Rainfall effects and explicit accumulation visuals remain; no 2D flood-surface solver is claimed. |
| FR-18 | Pending | Immutable baseline-copy scenario persistence and revisions. Editor route exists. |
| FR-19 | Pending | Persisted intervention placement, catalogue validation and real SWMM translations. Unsaved parameter UI exists. |
| FR-20 | Pending | Scenario graph traversal and affected-component highlight. |
| FR-21 | Pending | Compatible intervention-run comparison, differences and sourced indicative cost. Comparison route exists. |
| FR-22 | Partial | Saved inputs/results, run history, audit activity, JSON project export and basic actual-result PDF with hashes/diagnostics/assumptions. Spatial report figure and scenario comparison report remain. |
| FR-23 | Pending | External LLM action generation and clarification. UI has explicit disconnected state. |
| FR-24 | Pending | Validated, expiring, confirm-once AI proposal persistence. |
| FR-25 | Pending | Grounded external assistant explanations citing run values. |
| FR-26 | Pending | Grouped training/evaluation, artifact registry and approved ML inference. UI correctly displays unavailable model. |
| FR-27 | Pending | Versioned intervention catalogue, sourced costs and registered translators. Admin catalogue area explicitly indicates pending. |

## Solver contract in this increment

- SWMM engine 5.2.4 through PySWMM 2.1.0 in the recorded test runtime. Locked backend direct dependencies are in `backend/requirements.txt`.
- Supported: junctions, free outfalls, circular pipes, rectangular open channels, zero conduit offsets, Horton subcatchments, constant/time-varying rainfall and junction inflows. Storage, LID, pumps, weirs, groundwater, water quality and existing-model input parsing are not implemented.
- All accepted dimensions are metres; geographic interchange is EPSG:4326. Lengths use WGS84 geodesic distance; study-area enforcement uses PostGIS geography. A consistent vertical datum is supplied by the data owner, not inferred from road geometry.
- Catchment assumptions: 25% zero-depression impervious area; runoff routed to OUTLET; 100% routing fraction. Outfalls are free. These are explicitly retained in the manifest and require review before real engineering use.
- Left-constant load policy with whole-second input timestamps/durations; subsecond inputs are rejected. Inflow transitions are encoded over one second because SWMM linearly interpolates its inflow time series. Rainfall gage recording is one second; this can cause SWMM to reduce routing/wet-weather steps, and the engine warning is retained.
- Flooding volume uses positive node flooding rate multiplied by each actual adaptive solver interval (right-endpoint integration). First overflow and peak timings therefore have solver-step resolution; time-series visualization is sampled approximately once per minute.
- Junction surcharge uses the highest connected section crown at zero offsets; normalized node depth uses modeled maximum depth. Near-capacity starts at 90%; flooding/surcharge takes precedence. These interpretation rules are versioned initial policies, not calibrated engineering thresholds.
- Final report continuity diagnostics are read after the engine closes. Missing runoff diagnostics remain null for point-inflow-only cases; missing routing diagnostics reject the run. Absolute continuity error above 10% rejects the run under the initial policy.
- Per-run limits: 500 nodes, 24-hour modeled duration, 180 seconds wall time. These are execution bounds, not a passed 500-node/24-hour performance benchmark.
- A successful run publishes result series, metrics, generated `.inp`, `.rpt`, engine version, input hashes and output checksum. A cancelled/failed attempt has no published result.

## Architecture and operational status

The API owns durable records and private artifacts. The separate worker claims jobs through authenticated internal HTTP, sends heartbeats and uses attempt tokens for atomic completion. PostgreSQL/PostGIS is required. The schema bootstrap records baseline version 1; an explicit SQL baseline is included in `db/001_initial.sql`. Alembic-based future migrations are not implemented.

The local launcher serves the built React application and API from one origin. Native scripts and Docker Compose definitions are provided. Internet HTTPS deployment, scheduled backups, restoration rehearsal, multi-user load tests and production hardening are pending. Windows launcher behavior and the Docker image must be exercised on the target laptop; the recorded execution environment is Linux without a Docker engine.
