-- Additive migration from the 0.3 baseline. Back up before applying to live data.
BEGIN;
CREATE TABLE IF NOT EXISTS generation_jobs (
    id varchar(36) PRIMARY KEY,
    created_at timestamptz NOT NULL,
    project_id varchar(36) NOT NULL REFERENCES projects(id),
    name varchar(150) NOT NULL,
    state varchar(20) NOT NULL,
    stage varchar(150) NOT NULL,
    attempt varchar(64),
    heartbeat_at timestamptz,
    finished_at timestamptz,
    area_digest varchar(64) NOT NULL,
    boundary_json jsonb NOT NULL,
    config jsonb NOT NULL,
    network_id varchar(36) REFERENCES network_versions(id),
    source_manifest jsonb,
    error text
);
CREATE INDEX IF NOT EXISTS ix_generation_jobs_project_id ON generation_jobs(project_id);
CREATE INDEX IF NOT EXISTS ix_generation_jobs_state ON generation_jobs(state);
INSERT INTO gauge_schema_versions(version) VALUES (2) ON CONFLICT DO NOTHING;
COMMIT;
