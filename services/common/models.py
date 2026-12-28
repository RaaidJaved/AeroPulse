from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, UniqueConstraint, Text
from services.common.db import Base

# SQLAlchemy Database Models
class FlightTelemetryDB(Base):
    __tablename__ = "flight_telemetry"

    id = Column(Integer, primary_key=True, index=True)
    icao24 = Column(String(24), nullable=False, index=True)
    callsign = Column(String(16), nullable=True)
    origin_country = Column(String(64), nullable=True)
    longitude = Column(Float, nullable=True)
    latitude = Column(Float, nullable=True)
    baro_altitude = Column(Float, nullable=True)
    velocity = Column(Float, nullable=True)
    true_track = Column(Float, nullable=True)
    vertical_rate = Column(Float, nullable=True)
    flight_phase = Column(String(16), nullable=True)
    nearest_airport = Column(String(8), nullable=True, index=True)
    airport_distance_km = Column(Float, nullable=True)
    runway_crosswind_kts = Column(Float, nullable=True)
    landing_hazard_index = Column(Float, nullable=True)
    squawk = Column(String(8), nullable=True)
    emergency_flag = Column(Boolean, default=False, index=True)
    source = Column(String(32), nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("icao24", "recorded_at", name="uq_flight_recorded"),
    )

class BatchAuditDB(Base):
    __tablename__ = "batches"

    batch_id = Column(String(64), primary_key=True, index=True)
    source = Column(String(32), nullable=False)
    file_path = Column(Text, nullable=False)
    record_count = Column(Integer, default=0)
    status = Column(String(32), default="PENDING", index=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)

# Pydantic Schemas
class FlightTelemetryRecord(BaseModel):
    icao24: str
    callsign: Optional[str] = None
    origin_country: Optional[str] = None
    longitude: Optional[float] = None
    latitude: Optional[float] = None
    baro_altitude: Optional[float] = None
    velocity: Optional[float] = None
    true_track: Optional[float] = None
    vertical_rate: Optional[float] = None
    flight_phase: Optional[str] = "CRUISING"
    nearest_airport: Optional[str] = None
    airport_distance_km: Optional[float] = None
    runway_crosswind_kts: Optional[float] = 0.0
    landing_hazard_index: Optional[float] = 0.0
    squawk: Optional[str] = None
    emergency_flag: bool = False
    source: str = "opensky"
    recorded_at: datetime

class MetarReport(BaseModel):
    station: str
    temp_c: Optional[float] = None
    dewp_c: Optional[float] = None
    wind_dir_degrees: Optional[float] = None
    wind_speed_kts: Optional[float] = None
    wind_gust_kts: Optional[float] = None
    visibility_statute_miles: Optional[float] = None
    altimeter_inhg: Optional[float] = None
    cloud_cover: Optional[str] = None
    raw_text: Optional[str] = None
    recorded_at: datetime

class RawBatchPayload(BaseModel):
    batch_id: str
    source: str
    timestamp: datetime
    airports: dict = Field(default_factory=dict)
    flights: List[dict] = Field(default_factory=list)
    metar: List[dict] = Field(default_factory=list)

class BatchMessage(BaseModel):
    batch_id: str
    file_path: str
    source: str
    timestamp: str
    retry_count: int = 0
