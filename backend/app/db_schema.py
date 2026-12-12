"""Additive native catchment geometry migration, preserving existing polygons."""
from sqlalchemy import text


def upgrade_catchment_geometry(connection):
    kind=connection.scalar(text("SELECT type FROM geometry_columns WHERE f_table_schema=current_schema() AND f_table_name='catchments' AND f_geometry_column='geom'"))
    if kind=='POLYGON':
        connection.execute(text('ALTER TABLE catchments ALTER COLUMN geom TYPE geometry(MULTIPOLYGON,4326) USING ST_Multi(geom)'))
    elif kind!='MULTIPOLYGON':
        raise ValueError('Unexpected catchment geometry schema. Inspect the database before migration.')


def upgrade_scenarios(connection):
    """Schema v4, additive: create_all() adds new tables but never new columns on
    existing ones, so add those here. Safe to run on every start."""
    for statement in [
        "ALTER TABLE network_versions ADD COLUMN IF NOT EXISTS parent_version_id VARCHAR(36) REFERENCES network_versions(id)",
        "ALTER TABLE network_versions ADD COLUMN IF NOT EXISTS origin VARCHAR(20) NOT NULL DEFAULT 'import'",
        "ALTER TABLE simulation_runs ADD COLUMN IF NOT EXISTS scenario_revision_id VARCHAR(36) REFERENCES scenario_revisions(id)",
        "ALTER TABLE simulation_runs ADD COLUMN IF NOT EXISTS baseline_version_id VARCHAR(36) REFERENCES network_versions(id)",
        "CREATE INDEX IF NOT EXISTS ix_simulation_runs_scenario_revision_id ON simulation_runs (scenario_revision_id)",
    ]:
        connection.execute(text(statement))
