-- AeroPulse PostgreSQL Initialization Script
-- Idempotent schema creation with composite unique constraint for deduplication

CREATE TABLE IF NOT EXISTS flight_telemetry (
    id SERIAL PRIMARY KEY,
    icao24 VARCHAR(24) NOT NULL,
    callsign VARCHAR(16),
    origin_country VARCHAR(64),
    longitude DOUBLE PRECISION,
    latitude DOUBLE PRECISION,
    baro_altitude DOUBLE PRECISION,
    velocity DOUBLE PRECISION,
    true_track DOUBLE PRECISION,
    vertical_rate DOUBLE PRECISION,
    flight_phase VARCHAR(16),
    nearest_airport VARCHAR(8),
    airport_distance_km DOUBLE PRECISION,
    runway_crosswind_kts DOUBLE PRECISION,
    landing_hazard_index DOUBLE PRECISION,
    squawk VARCHAR(8),
    emergency_flag BOOLEAN DEFAULT FALSE,
    source VARCHAR(32) NOT NULL,
    recorded_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_flight_recorded UNIQUE (icao24, recorded_at)
);

CREATE INDEX IF NOT EXISTS idx_flight_recorded_at ON flight_telemetry (recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_flight_airport ON flight_telemetry (nearest_airport);
CREATE INDEX IF NOT EXISTS idx_flight_emergency ON flight_telemetry (emergency_flag);
CREATE INDEX IF NOT EXISTS idx_flight_icao ON flight_telemetry (icao24);

-- Batches Audit Ledger
CREATE TABLE IF NOT EXISTS batches (
    batch_id VARCHAR(64) PRIMARY KEY,
    source VARCHAR(32) NOT NULL,
    file_path TEXT NOT NULL,
    record_count INT DEFAULT 0,
    status VARCHAR(32) DEFAULT 'PENDING',
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX IF NOT EXISTS idx_batches_status ON batches (status);
CREATE INDEX IF NOT EXISTS idx_batches_created_at ON batches (created_at DESC);
