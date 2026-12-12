-- Preserve disjoint/self-touching catchment map regions as valid MultiPolygons.
BEGIN;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM geometry_columns WHERE f_table_schema=current_schema()
      AND f_table_name='catchments' AND f_geometry_column='geom' AND type='POLYGON') THEN
    ALTER TABLE catchments ALTER COLUMN geom TYPE geometry(MULTIPOLYGON,4326) USING ST_Multi(geom);
  END IF;
END $$;
INSERT INTO gauge_schema_versions(version) VALUES (3) ON CONFLICT DO NOTHING;
COMMIT;
