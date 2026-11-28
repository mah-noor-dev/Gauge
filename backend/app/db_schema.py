"""Additive native catchment geometry migration, preserving existing polygons."""
from sqlalchemy import text


def upgrade_catchment_geometry(connection):
    kind=connection.scalar(text("SELECT type FROM geometry_columns WHERE f_table_schema=current_schema() AND f_table_name='catchments' AND f_geometry_column='geom'"))
    if kind=='POLYGON':
        connection.execute(text('ALTER TABLE catchments ALTER COLUMN geom TYPE geometry(MULTIPOLYGON,4326) USING ST_Multi(geom)'))
    elif kind!='MULTIPOLYGON':
        raise ValueError('Unexpected catchment geometry schema. Inspect the database before migration.')
