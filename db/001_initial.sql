-- Gauge baseline schema migration 001. Requires PostgreSQL 15+ and PostGIS 3.

-- Run in an empty, dedicated application database. ORM bootstrap is app.cli init-db.

CREATE EXTENSION IF NOT EXISTS postgis;


CREATE TABLE IF NOT EXISTS users (
	name VARCHAR(100) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	password_hash TEXT NOT NULL, 
	role VARCHAR(10) NOT NULL, 
	active BOOLEAN NOT NULL, 
	failures INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email)
)

;


CREATE TABLE IF NOT EXISTS auth_sessions (
	user_id VARCHAR(36) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	csrf_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
)

;

CREATE INDEX IF NOT EXISTS ix_auth_sessions_user_id ON auth_sessions (user_id);


CREATE TABLE IF NOT EXISTS password_reset_tokens (
	user_id VARCHAR(36) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used BOOLEAN NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (token_hash)
)

;


CREATE TABLE IF NOT EXISTS projects (
	owner_id VARCHAR(36) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description TEXT NOT NULL, 
	boundary geometry(POLYGON,4326), 
	boundary_json JSONB, 
	area_m2 FLOAT, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

;

CREATE INDEX IF NOT EXISTS idx_projects_boundary ON projects USING gist (boundary);

CREATE INDEX IF NOT EXISTS ix_projects_owner_id ON projects (owner_id);


CREATE TABLE IF NOT EXISTS artifacts (
	project_id VARCHAR(36) NOT NULL, 
	original_name VARCHAR(150) NOT NULL, 
	storage_key VARCHAR(64) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	media_type VARCHAR(100) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
)

;

CREATE INDEX IF NOT EXISTS ix_artifacts_project_id ON artifacts (project_id);


CREATE TABLE IF NOT EXISTS audit_events (
	actor_id VARCHAR(36), 
	project_id VARCHAR(36), 
	action VARCHAR(80) NOT NULL, 
	details JSONB NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
)

;

CREATE INDEX IF NOT EXISTS ix_audit_events_project_id ON audit_events (project_id);


CREATE TABLE IF NOT EXISTS network_versions (
	project_id VARCHAR(36) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	version INTEGER, 
	status VARCHAR(12) NOT NULL, 
	payload JSONB NOT NULL, 
	validation JSONB NOT NULL, 
	digest VARCHAR(64) NOT NULL, 
	source_note TEXT NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (project_id, version), 
	FOREIGN KEY(project_id) REFERENCES projects (id)
)

;

CREATE INDEX IF NOT EXISTS ix_network_versions_project_id ON network_versions (project_id);


CREATE TABLE IF NOT EXISTS load_scenarios (
	project_id VARCHAR(36) NOT NULL, 
	network_id VARCHAR(36) NOT NULL, 
	revision INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	payload JSONB NOT NULL, 
	digest VARCHAR(64) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (project_id, revision), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(network_id) REFERENCES network_versions (id)
)

;

CREATE INDEX IF NOT EXISTS ix_load_scenarios_project_id ON load_scenarios (project_id);


CREATE TABLE IF NOT EXISTS nodes (
	network_id VARCHAR(36) NOT NULL, 
	asset_key VARCHAR(64) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	geom geometry(POINT,4326), 
	invert_m FLOAT NOT NULL, 
	max_depth_m FLOAT NOT NULL, 
	source_label VARCHAR(30) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (network_id, asset_key), 
	FOREIGN KEY(network_id) REFERENCES network_versions (id)
)

;

CREATE INDEX IF NOT EXISTS ix_nodes_network_id ON nodes (network_id);

CREATE INDEX IF NOT EXISTS idx_nodes_geom ON nodes USING gist (geom);


CREATE TABLE IF NOT EXISTS catchments (
	network_id VARCHAR(36) NOT NULL, 
	asset_key VARCHAR(64) NOT NULL, 
	outlet_node_id VARCHAR(36) NOT NULL, 
	geom geometry(POLYGON,4326), 
	properties JSONB NOT NULL, 
	source_label VARCHAR(30) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (network_id, asset_key), 
	FOREIGN KEY(network_id) REFERENCES network_versions (id), 
	FOREIGN KEY(outlet_node_id) REFERENCES nodes (id)
)

;

CREATE INDEX IF NOT EXISTS ix_catchments_network_id ON catchments (network_id);

CREATE INDEX IF NOT EXISTS idx_catchments_geom ON catchments USING gist (geom);


CREATE TABLE IF NOT EXISTS links (
	network_id VARCHAR(36) NOT NULL, 
	asset_key VARCHAR(64) NOT NULL, 
	from_node_id VARCHAR(36) NOT NULL, 
	to_node_id VARCHAR(36) NOT NULL, 
	geom geometry(LINESTRING,4326), 
	properties JSONB NOT NULL, 
	source_label VARCHAR(30) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (network_id, asset_key), 
	FOREIGN KEY(network_id) REFERENCES network_versions (id), 
	FOREIGN KEY(from_node_id) REFERENCES nodes (id), 
	FOREIGN KEY(to_node_id) REFERENCES nodes (id)
)

;

CREATE INDEX IF NOT EXISTS idx_links_geom ON links USING gist (geom);

CREATE INDEX IF NOT EXISTS ix_links_network_id ON links (network_id);


CREATE TABLE IF NOT EXISTS simulation_runs (
	project_id VARCHAR(36) NOT NULL, 
	network_id VARCHAR(36) NOT NULL, 
	load_id VARCHAR(36) NOT NULL, 
	state VARCHAR(20) NOT NULL, 
	progress FLOAT NOT NULL, 
	attempt VARCHAR(64), 
	heartbeat_at TIMESTAMP WITH TIME ZONE, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	manifest JSONB NOT NULL, 
	summary JSONB, 
	result_key VARCHAR(64), 
	error TEXT, 
	id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES projects (id), 
	FOREIGN KEY(network_id) REFERENCES network_versions (id), 
	FOREIGN KEY(load_id) REFERENCES load_scenarios (id)
)

;

CREATE INDEX IF NOT EXISTS ix_simulation_runs_state ON simulation_runs (state);

CREATE INDEX IF NOT EXISTS ix_simulation_runs_project_id ON simulation_runs (project_id);

CREATE TABLE IF NOT EXISTS gauge_schema_versions (version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());

INSERT INTO gauge_schema_versions(version) VALUES (1) ON CONFLICT DO NOTHING;
