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

## Scenarios (FR-18, FR-19, FR-20) — Planned

| Method | Route | Body | Returns |
| --- | --- | --- | --- |
| POST | `/api/v1/projects/{pid}/scenarios` | `{name, baseline_network_id}` | Scenario with revision 1 (no interventions) |
| GET | `/api/v1/projects/{pid}/scenarios` | – | List: scenario, latest revision, its runs |
| GET | `/api/v1/scenarios/{sid}` | – | Scenario + all revisions |
| POST | `/api/v1/scenarios/{sid}/interventions/preview` | `InterventionDraft` | `{ok, errors, diff, affected}`; saves nothing |
| POST | `/api/v1/scenarios/{sid}/interventions` | `InterventionDraft + expected_revision` | New revision (409 if `expected_revision` is stale) |
| DELETE | `/api/v1/scenarios/{sid}/interventions/{index}?expected_revision=n` | – | New revision without that item |
| GET | `/api/v1/scenario-revisions/{rev_id}/affected/{index}` | – | `{upstream: [ids], downstream: [ids], basis: "connectivity"}` |

`InterventionDraft`:
```json
{"type_code": "pipe_enlarge", "targets": {"link_id": "P1"}, "params": {"new_diameter_m": 0.9}}
```
Targets by `target_kind`: `pipe` → `{link_id}`, `node_pair` → `{from_node, to_node}`, `junction` → `{node_id}`, `catchment` → `{catchment_id}`.

`diff` (for map highlighting): `{"changed": [{"id", "field", "from", "to"}], "added": [ids], "removed": []}`. New assets use IDs prefixed `SCN_`.

Scenario runs: `POST /api/v1/projects/{pid}/runs` gains optional `scenario_revision_id`; the load must be pinned to the scenario's baseline network (BR-7).

## Comparison (FR-21, FR-22) — Planned

| Method | Route | Body | Returns |
| --- | --- | --- | --- |
| POST | `/api/v1/projects/{pid}/comparisons` | `{baseline_run_id, scenario_run_ids: [≤4]}` | Comparison manifest (409 + reason if runs differ in baseline, load or policy) |
| GET | `/api/v1/comparisons/{cid}` | – | Saved manifest |
| GET | `/api/v1/comparisons/{cid}/report` | – | PDF |
