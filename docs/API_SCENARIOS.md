# Scenario slice API contract

Owner: Ali (backend). Frontend: Mahnoor. Status per route is marked **Live** or **Planned**.
Planned shapes are the agreed target; change them only together and update this file in the same PR.

All routes need a signed-in session (cookie + `X-CSRF-Token` on writes), like the rest of `/api/v1`.
Errors: `422 {detail}` invalid input, `403` not allowed, `404` not found, `409` stale or incompatible.

## Catalogue (FR-27)

### `GET /api/v1/catalogue/current` — Live
Latest published catalogue. Render intervention forms from `items[].parameters` (MAIN-2); do not hard-code types.

```json
{
  "id": "uuid", "version_no": 1, "currency": "PKR", "cost_year": 2026,
  "content_hash": "sha256", "note": "Seeded v1: ...", "created_at": "ISO-8601",
  "items": [
    {
      "type_code": "pipe_enlarge", "label": "Enlarge pipe", "target_kind": "pipe",
      "parameters": [{"name": "new_diameter_m", "label": "New diameter", "unit": "m",
                       "min": 0.15, "max": 3.0, "default": 0.9, "step": 0.05}],
      "unit_cost": null, "cost_unit": "m", "cost_basis": "per_metre_length",
      "cost_available": false, "source_note": "Awaiting sourced rates. ..."
    }
  ]
}
```

`target_kind` tells the UI what the user must select on the map:
`pipe` (one link), `node_pair` (from and to node, for a new pipe), `junction` (one node), `catchment` (one catchment).

Seed v1 types: `pipe_enlarge`, `new_pipe`, `storage_tank`, `permeable_surface`, `partial_blockage`.
`unit_cost: null` means **Unavailable**. Never display it as 0.

### `POST /api/v1/admin/catalogue` — Live (Admin only)
Publishes a new immutable version; older versions stay for existing scenarios.
Body: `{currency, cost_year, note, items: [{type_code, label, target_kind, parameters, unit_cost, cost_unit, cost_basis, source_note}]}`.
Rules: each default within min..max; a non-null `unit_cost` needs a `source_note` (422 otherwise). Returns the same shape as GET.

## Scenarios (FR-18, FR-19, FR-20) — Live

| Method | Route | Body / query | Returns |
| --- | --- | --- | --- |
| POST | `/api/v1/projects/{pid}/scenarios` | `{name, baseline_network_id}` | `Scenario` (full) — revision 1, no interventions, effective network = baseline |
| GET | `/api/v1/projects/{pid}/scenarios` | – | `[Scenario]` (without `revisions`) |
| GET | `/api/v1/scenarios/{sid}` | – | `Scenario` (full) |
| DELETE | `/api/v1/scenarios/{sid}` | – | 204, soft delete |
| POST | `/api/v1/scenarios/{sid}/interventions/preview` | `InterventionDraft` | `Preview`; saves nothing |
| POST | `/api/v1/scenarios/{sid}/interventions` | `InterventionDraft + expected_revision` | `Scenario` (full) with the new revision; 409 stale, 422 invalid |
| DELETE | `/api/v1/scenarios/{sid}/interventions/{index}` | `?expected_revision=n` | `Scenario` (full); replays the remaining list |
| GET | `/api/v1/scenario-revisions/{rev_id}/affected/{index}` | – | `Affected` |
| GET | `/api/v1/networks/{effective_network_id}` | – | Existing network view; `geojson` holds the changed network |

`InterventionDraft` — targets depend on the catalogue item's `target_kind`:
```json
{"type_code": "pipe_enlarge", "targets": {"link_id": "P1"}, "params": {"new_diameter_m": 0.9}}
```
`pipe` → `{link_id}`, `node_pair` → `{from_node, to_node}` (new pipe; must run downhill), `junction` → `{node_id}`, `catchment` → `{catchment_id}`.
`params` must contain exactly the catalogue parameter names, within min..max.

`Scenario`:
```json
{"id": "...", "project_id": "...", "name": "Enlarge P1", "baseline_network_id": "...", "current_revision": 2,
 "created_at": "...", "latest": Revision, "runs": [{"id", "scenario_revision_id", "load_id", "state", "summary", "created_at"}],
 "revisions": [Revision]}
```
`Revision`:
```json
{"id": "...", "revision": 2, "effective_network_id": "...", "catalogue_version_id": "...", "content_hash": "...",
 "interventions": [{"type_code": "pipe_enlarge", "targets": {"link_id": "P1"}, "params": {"new_diameter_m": 0.9},
                    "diff": {"changed": [{"id": "P1", "field": "diameter_m", "from": 0.45, "to": 0.9}], "added": [], "removed": []},
                    "cost": {"quantity": 91.2, "unit": "m", "cost_basis": "per_metre_length", "unit_cost": null,
                             "currency": "PKR", "cost_year": 2026, "total": null, "available": false}}],
 "total_cost": {"available": false, "total": null, "currency": "PKR", "cost_year": 2026}, "created_at": "..."}
```
A new pipe gets an ID assigned by the system: `SCN_P1`, `SCN_P2`… (native SWMM models: `L_SCN_P1`); it appears in `diff.added` and in `targets.new_link_id`.

`Preview`: `{ok, errors: [text], intervention, diff, cost, affected, warnings, based_on_revision}`; when `ok` is false only `errors` is filled.

`Affected`: `{changed: [ids], upstream: [ids], downstream: [ids], basis: "connectivity", note}`. Label in the UI: "connected, not proven hydraulic benefit".

Map labels in the effective network: changed assets carry `properties.scenario_change = {index, type_code}`; new pipes have `source_label: "Proposed"`.

Scenario run: `POST /api/v1/projects/{pid}/runs` with `{network_id: <baseline id>, load_id: <load saved on the baseline>, scenario_revision_id}` (BR-7). Run views now include `baseline_network_id` and `scenario_revision_id`.

## Comparison (FR-21, FR-22) — Live

| Method | Route | Body | Returns |
| --- | --- | --- | --- |
| POST | `/api/v1/projects/{pid}/comparisons` | `{baseline_run_id, scenario_run_ids: [1..4]}` | `Comparison` (201); `409 {detail: {message, reasons: [text]}}` if not comparable |
| GET | `/api/v1/projects/{pid}/comparisons` | – | `[Comparison]` with `summary` instead of `result` |
| GET | `/api/v1/comparisons/{cid}` | – | `Comparison` |
| GET | `/api/v1/comparisons/{cid}/report` | – | PDF (landscape) |

Comparable only when (BR-7): the reference run is a baseline run; every scenario run is a scenario run; all SUCCEEDED; same project, same baseline network version, same load (id and hash), same capacity policy. Each failed rule becomes one entry in `reasons` — show them as a list.

`Comparison`:
```json
{"id": "...", "project_id": "...", "baseline_run_id": "...", "scenario_run_ids": ["..."], "created_at": "...",
 "manifest": {"baseline_network_version": 1, "baseline_network_digest": "...", "load_name": "...", "load_revision": 1, "load_hash": "...",
              "metric_policy": "...", "scenario_revisions": [{"run_id", "revision_id", "content_hash", "network_hash", "artifact_sha256"}], "...": "..."},
 "result": {
   "policy": "gauge-compare-v1", "tolerances": {"overflow_m3": 0.5, "overflow_relative": 0.01, "depth_m": 0.01},
   "baseline": {"verdict", "overflow_volume_m3", "overflow_point_count", "peak_depth_m", "first_overflow_s"},
   "scenarios": [{
     "run_id", "scenario_id", "scenario_name", "revision", "interventions": [{"type_code", "targets", "params"}],
     "summary": {"verdict", "overflow_volume_m3", "overflow_point_count", "peak_depth_m", "first_overflow_s",
                 "overflow_reduction_m3", "overflow_reduction_pct", "overflow_points_change", "first_overflow_delay_s"},
     "cost": {"available": false, "total": null, "currency": "PKR", "cost_year": 2026, "per_m3_overflow_reduced": null},
     "asset_counts": {"better": 1, "worse": 3, "unchanged": 3, "new": 0},
     "assets": [{"id": "J2", "kind": "junction", "outcome": "worse",
                 "status": {"baseline": "Within capacity", "scenario": "Overloaded"},
                 "overflow_volume_m3": {"baseline", "scenario", "delta"}, "max_depth_m": {...}, "peak_flow_m3s": {...}}]
   }],
   "notes": ["..."]
 }}
```
`assets` is sorted worse first, then better, new, unchanged. `outcome` rule: capacity status first, then overflow volume beyond tolerance, then peak depth (only for assets already near/over capacity). Use it to colour the map (better green, worse red, new = proposed).
Show `cost.available == false` as **Unavailable**, never 0. `overflow_reduction_m3` can be negative (scenario is worse).
