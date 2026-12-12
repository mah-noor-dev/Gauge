# Gauge implementation increment

Gauge is a React/TypeScript + CesiumJS web application backed by FastAPI, PostgreSQL/PostGIS and a separate real PySWMM worker. The Git checkout contains editable source. Native Windows startup builds missing or changed frontend sources and therefore requires Node.js 22+ alongside Python 3.12. See [the current handover](docs/HANDOVER_DEC10.md) before continuing either member’s work.

## Start on Windows

1. Extract the **whole ZIP** into a normal folder, for example `C:\Gauge`. Do not run it from inside the ZIP.
2. Double-click **Start-Gauge.cmd**.
3. If a running Docker Desktop installation is detected, the script generates local secrets, builds the containers, starts PostgreSQL/PostGIS + API + worker, and opens **http://localhost:8080**.
4. If Docker is unavailable, the script checks for **64-bit Python 3.12**, creates an isolated Python environment, installs the pinned dependencies, and starts the native setup. A local **PostgreSQL 15+ installation with PostGIS 3** is required for this route. The first-run wizard asks for your PostgreSQL administrator connection locally, creates a dedicated database and application role, and saves only the application configuration. The administrator password is not saved.
5. Create your own account in the application. No shared or hardcoded account is shipped.

The first run needs Internet access to download dependencies or container images. Street-map tiles and optional email services also require Internet. Local account, project, import, load and simulation operations use the local backend and database. A running database is required; there is no silent SQLite or browser-storage fallback.

Official installers: [Python](https://www.python.org/downloads/windows/), [PostgreSQL for Windows](https://www.postgresql.org/download/windows/), [PostGIS installation guidance](https://postgis.net/documentation/getting_started/), [Docker Desktop](https://www.docker.com/products/docker-desktop/). For a native Windows PostgreSQL installation, install the matching PostGIS package using the PostgreSQL installer/Stack Builder before running the database wizard.

If Windows does not allow the downloaded launcher to run, use the PowerShell command below from the extracted project folder after reviewing the script:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-Gauge.ps1
```

### Start and stop later

Run `Start-Gauge.cmd` again. In native mode keep the terminal open and press **Ctrl+C** to stop API and worker. In Docker mode use:

```powershell
docker compose stop
```

Container volumes retain database records and artifacts. `docker compose down -v` deletes those volumes; it is not part of normal shutdown.

## First working assessment

1. Register, sign in, and create a named project.
2. In **Map workspace**, upload `examples/study_area.geojson` or draw your own study polygon. Confirm and save it. The backend enforces the 5 km² limit.
3. Open **Network preparation** and upload `examples/reference_network.geojson`. Describe the source accurately: **Synthetic engineering reference input; not surveyed; assumed common vertical datum**.
4. Review field mapping, validate the file, review the warnings, and accept the network. A numbered immutable version and spatial node/link/catchment records are saved.
5. Open **Load scenarios**. Enter a name, set simulation duration to 120 minutes, rainfall to 25 mm/h for 60 minutes, and save the revision. All numbers here are user-entered test assumptions.
6. Check that the worker is **Online**, then run the capacity check. Open **Capacity results** for stored series, element selection and time playback.
7. To test point inflow, disable rainfall and enable point inflow at `J1`; enter **300 m³ over 30 minutes** in a 120-minute simulation. The calculated flow is **0.1667 m³/s**. Save a new revision and run it.
8. To exercise a flooding case on the same synthetic network, use a separate load with a 30-minute simulation and **30,000 m³ over 15 minutes** at `J1`. This is a deliberate stress-test input, not observed weather or a real-city claim.
9. Reopen the project after refreshing the browser. Inputs and successful results should remain. Export the run PDF and project JSON if needed.

The reference files contain a geographically placed, **synthetic** engineering network. Coordinates, pipe sizes, elevations, catchment parameters and loads are assumptions. They are never represented as surveyed drainage data. The actual software accepts and computes from supplied files and inputs. A real-world assessment requires suitable real-world input data and engineering review.

## Working scope

- Registration/login/logout, Argon2 password hashing, hashed server sessions, CSRF checks, five-attempt lockout, User/Admin checks and project ownership.
- Account administration with current-role checks, deactivation and final-active-administrator protection. Password reset has a real SMTP path but requires configuration; SMTP delivery has not been exercised in this environment.
- Project creation, rename, open and soft deletion; persisted GeoJSON polygons; PostGIS geography area checks; accepted-network boundary locking.
- Real CSV/GeoJSON/SWMM `.inp` upload, mapping where needed, normalization, required-field/unit/geometry/topology checks, blocking errors, warnings and immutable acceptance.
- Versioned rainfall and junction/storage inflow loads, profile CSV/table editing, unit conversion and server validation.
- A bounded SWMM adapter for junctions, free outfalls, circular pipes, rectangular open channels, Horton catchments, rainfall and junction inflows. Separate durable-job worker, cancellation, final continuity checks and stored output.
- Results map, element depth/flow series, status timeline, run history, audit activity, basic PDF export and project JSON export.
- All twelve SDD screen routes have a consistent interface. Intervention, comparison, AI, ML and catalogue routes explicitly show their integration status.

The exact SRS requirement matrix and technical limits are in `docs/IMPLEMENTATION_STATUS.md`. This is a working increment, not a claim that the complete SRS or an audited completion percentage has been achieved.

## Remaining implementation

Live Lahore generation source access and extent/outfall review; GeoPackage import; CRS/unit conversion for non-SWMM GIS files; direct channel-inflow attachments; persisted intervention scenarios and catalogue; hydraulic intervention translation and comparison; external LLM actions; ML training/inference; configured high-resolution terrain/buildings; complete flood playback effects; production HTTPS deployment and backup/restore scheduling.

Pending functions do not fabricate stored records, costs, ML accuracy, assistant replies or simulation results. Native `.inp` import now preserves supported hydraulic sections, accepts a declared CRS or explicit schematic display placement, and converts SI/US hydraulic units. Pumps, weirs, orifices, external file references and other unsupported nonempty sections are rejected explicitly. SWMManywhere generation is integrated with a durable review queue; live Lahore source downloads are still blocked in the recorded environment. It is not yet a verified Lahore pilot.

## Manual setup on Linux/macOS or an already configured Windows environment

Use 64-bit Python 3.12, PostgreSQL/PostGIS, and the provided built frontend:

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-generation.txt
python scripts/configure.py
python scripts/start.py
```

Alternatively create your own database/role, enable PostGIS as an administrator, and create `.env` from `.env.example` with your actual connection URL and a random worker token. URL-encode any special characters in a manually entered database password.

The launcher checks services and exits with an error if they fail. It does not install PostgreSQL/PostGIS automatically. It binds the application to the local machine by default.

### Create an administrator

Regular registration always creates a User. Create a separate administrator from your terminal:

```bash
# Native: activate .venv, then run from the project folder:
python scripts/admin.py

# Docker, from the project folder:
docker compose exec api python -m app.cli create-admin --email your-address@example.com --name "Your Name"
```

The native command prompts for the email and password. The Docker command prompts for the password. Both refuse to overwrite an existing account.

### Rebuild frontend after changes

Install Node.js 22+:

```bash
cd frontend
npm ci
npm run build
```

The build copies Cesium workers, widgets and assets locally. Map code is loaded separately from sign-in/dashboard code. For development, configure `.env`, install frontend dependencies, activate the Python environment, and run `python scripts/dev.py`. Vite proxies `/api` to the backend on port 8000.

## Verification

The recorded verification uses real PostgreSQL/PostGIS, HTTP requests and a separately running PySWMM worker. Pure domain/engine tests run with:

```bash
python -m pip install -r backend/requirements-dev.txt -r backend/requirements-generation.txt
cd backend
python -m pytest tests -q
```

`backend/tests/integration_check.py` runs a separate real-service integration suite. Use **only an isolated test database and API**; it creates and mutates test accounts/projects. Start API and worker against that isolated database, set `DATABASE_URL` to the same test database and explicitly set `GAUGE_ALLOW_TEST_MUTATIONS=1`. Set `GAUGE_TEST_API` if its origin differs from `http://127.0.0.1:8000`, then run the script from `backend/`. It does not replace PostgreSQL with a mock database.

See `docs/VERIFICATION.md` for the actual checks and limitations of this handover. The Windows launcher and Docker image require verification on your Windows laptop; this build environment runs Linux and has no Docker engine.

## Configuration and data

- `.env` contains private credentials. It is excluded from the source package and Git.
- Native database records reside in your PostgreSQL instance; uploaded files and run artifacts use the configured `GAUGE_DATA_DIR` (default launcher setting: project `data/`).
- Docker persists records in `gauge_database` and artifacts in `gauge_artifacts` named volumes.
- API documentation: **http://localhost:8080/api/docs**.
- The API and worker must share the same random `GAUGE_WORKER_TOKEN`; clients never receive it.
- Local HTTP uses `COOKIE_SECURE=false`. Internet deployment requires HTTPS, `COOKIE_SECURE=true`, service supervision, private database access, worker authentication, resource limits and tested backups.
- SMTP integration uses `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` and `PUBLIC_ORIGIN`. Provider secrets remain on the server.
- Basemap attribution is retained in Cesium. Map imagery is not reproduced in the current PDF report.
- Bundled DejaVu fonts retain their license in `backend/fonts/LICENSE.txt`.

## Source layout

| Path | Responsibility |
| --- | --- |
| `frontend/src/main.tsx` | Application routes, core forms, dashboards and result views |
| `frontend/src/MapView.tsx` | Cesium map, polygon drawing, layers and element picking |
| `frontend/src/api.ts` | Cookie/CSRF-aware API client |
| `backend/app/main.py` | HTTP contracts, ownership, validation orchestration and reports |
| `backend/app/models.py` | PostgreSQL/PostGIS tables and constraints |
| `backend/app/domain.py` | Geometry, network, unit and time-profile validation |
| `backend/app/solver.py` | Normalized input-to-SWMM translation and output extraction |
| `backend/app/worker.py` | Internal HTTP job lease/progress/completion loop |
| `backend/app/cli.py` | Database bootstrap and admin provisioning |
| `scripts/` | Windows/native setup and service launch |
| `examples/` | Clearly labelled valid/invalid reference inputs |
| `docs/` | Requirement status and verification record |

## Two network input routes (0.4)

In **Network preparation**, choose **Import existing data** or **Generate estimated network**. For `.inp`, upload a self-contained model, enter its actual source EPSG code, describe its source, validate, acknowledge warnings, and accept. Use schematic placement only when the coordinates are local schematic XY; it never establishes a surveyed geographical position. Native storage nodes and original hydraulic lengths, dimensions, catchment areas, offsets and source options are retained. Saved Gauge loads replace original rainfall and external node inflow series explicitly.

Generation uses SWMManywhere 0.2.4 in a separate supervised child process. Native startup includes the generation worker when the optional generation dependencies are installed; Docker Compose includes a separate `generation` service and private persistent volume. Source downloads require Internet and source-provider availability. A failed download remains failed, and output outside the study area remains blocked for review. No network is fabricated when a provider fails.

The generation worker’s private directory retains source artifacts, original `.inp`, logs and hashes. Generated infrastructure remains **Estimated** after acceptance. A generation job creates a draft; the user must review and accept it before simulation. Cancellation, expired leases and changed study areas prevent publication of stale/partial success.

On a pre-existing 0.3 database, `python -m app.cli init-db` adds the generation queue and records schema version 2 without resetting records. `db/002_generation.sql` is the equivalent additive SQL migration after the baseline. Back up live records first. Alembic migration management is still pending.

Native/generation integration contracts can be reproduced with `python -m tests.generation_integration_check` from `backend/` against the same isolated API and database. Keep the hydraulic worker running and the generation worker stopped for that deterministic suite. It submits clearly identified synthetic completion inputs to test the queue, not live provider downloads.
