-- Schema v4: scenarios, intervention catalogue and comparisons (FR-18..FR-22, FR-27).
-- Additive only. `python -m app.cli init-db` applies the same change automatically
-- (models.create_all + db_schema.upgrade_scenarios + catalogue seed); this file is
-- the reviewable SQL record. Back up before applying to live data.
BEGIN;
ALTER TABLE network_versions ADD COLUMN IF NOT EXISTS parent_version_id varchar(36) REFERENCES network_versions(id);
ALTER TABLE network_versions ADD COLUMN IF NOT EXISTS origin varchar(20) NOT NULL DEFAULT 'import'; -- import | estimate | scenario

CREATE TABLE IF NOT EXISTS catalogue_versions (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version_no integer NOT NULL UNIQUE,
    currency varchar(3) NOT NULL,
    cost_year integer NOT NULL,
    author_id varchar(36) REFERENCES users(id),
    content_hash varchar(64) NOT NULL,
    status varchar(12) NOT NULL,
    note text NOT NULL
);

CREATE TABLE IF NOT EXISTS catalogue_items (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    catalogue_version_id varchar(36) NOT NULL REFERENCES catalogue_versions(id),
    type_code varchar(30) NOT NULL,
    label varchar(80) NOT NULL,
    target_kind varchar(20) NOT NULL,
    parameters jsonb NOT NULL,   -- [{name,label,unit,min,max,default,step}]
    unit_cost double precision,  -- NULL = unavailable; never shown as 0
    cost_unit varchar(20) NOT NULL,
    cost_basis varchar(40) NOT NULL,
    source_note text NOT NULL,
    UNIQUE (catalogue_version_id, type_code)
);
CREATE INDEX IF NOT EXISTS ix_catalogue_items_catalogue_version_id ON catalogue_items(catalogue_version_id);

CREATE TABLE IF NOT EXISTS scenarios (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    project_id varchar(36) NOT NULL REFERENCES projects(id),
    baseline_version_id varchar(36) NOT NULL REFERENCES network_versions(id),
    name varchar(120) NOT NULL,
    current_revision integer NOT NULL,
    deleted_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_scenarios_project_id ON scenarios(project_id);

CREATE TABLE IF NOT EXISTS scenario_revisions (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    scenario_id varchar(36) NOT NULL REFERENCES scenarios(id),
    revision integer NOT NULL,
    catalogue_version_id varchar(36) NOT NULL REFERENCES catalogue_versions(id),
    effective_network_id varchar(36) NOT NULL REFERENCES network_versions(id),
    interventions jsonb NOT NULL, -- ordered list: type_code, targets, params, diff, cost snapshot
    content_hash varchar(64) NOT NULL,
    author_id varchar(36) REFERENCES users(id),
    UNIQUE (scenario_id, revision)
);
CREATE INDEX IF NOT EXISTS ix_scenario_revisions_scenario_id ON scenario_revisions(scenario_id);

ALTER TABLE simulation_runs ADD COLUMN IF NOT EXISTS scenario_revision_id varchar(36) REFERENCES scenario_revisions(id);
ALTER TABLE simulation_runs ADD COLUMN IF NOT EXISTS baseline_version_id varchar(36) REFERENCES network_versions(id);
CREATE INDEX IF NOT EXISTS ix_simulation_runs_scenario_revision_id ON simulation_runs(scenario_revision_id);

CREATE TABLE IF NOT EXISTS comparisons (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    project_id varchar(36) NOT NULL REFERENCES projects(id),
    baseline_run_id varchar(36) NOT NULL REFERENCES simulation_runs(id),
    scenario_run_ids jsonb NOT NULL,
    manifest jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_comparisons_project_id ON comparisons(project_id);

INSERT INTO gauge_schema_versions(version) VALUES (4) ON CONFLICT DO NOTHING;
COMMIT;
