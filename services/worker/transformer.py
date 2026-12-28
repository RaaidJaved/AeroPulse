import math
from typing import List, Dict, Any, Optional
from services.common.models import RawBatchPayload, FlightTelemetryRecord
from services.common.hazard_calculator import (
    haversine_distance_km,
    calculate_flight_phase,
    calculate_crosswind_kts,
    calculate_landing_hazard_index,
    is_emergency_squawk
)

class FlightTransformer:
    def __init__(self, default_airports: Optional[Dict[str, Any]] = None):
        self.default_airports = default_airports or {}

    @staticmethod
    def _safe_float(val: Any, default: Optional[float]) -> Optional[float]:
        if val is None:
            return default
        try:
            num = float(val) if isinstance(val, (int, float)) else float(str(val).strip().rstrip("+"))
            return num if math.isfinite(num) else default
        except (ValueError, TypeError):
            return default

    def transform_batch(self, payload: RawBatchPayload) -> List[FlightTelemetryRecord]:
        by_icao24: Dict[str, FlightTelemetryRecord] = {}
        airports_map = payload.airports or self.default_airports

        # Index METAR reports by airport station
        metar_by_station = {}
        for m in payload.metar:
            station = m.get("station")
            if station:
                metar_by_station[station] = m

        for f in payload.flights:
            # Skip parked/taxiing ground aircraft so radar shows airborne traffic only
            if f.get("on_ground") is True:
                continue

            icao24 = str(f.get("icao24") or "").strip().lower()[:24]
            if not icao24:
                continue

            lat = self._safe_float(f.get("latitude"), None)
            lon = self._safe_float(f.get("longitude"), None)
            alt = self._safe_float(f.get("baro_altitude"), None)
            vel = self._safe_float(f.get("velocity"), None)
            track = self._safe_float(f.get("true_track"), None)
            vr = self._safe_float(f.get("vertical_rate"), None)
            squawk = str(f.get("squawk") or "").strip()[:8]

            # Flight vertical phase
            phase = calculate_flight_phase(vr)

            # Nearest airport & landing hazard calculation
            nearest_apt = None
            min_dist = float("inf")

            if lat is not None and lon is not None:
                for apt_code, apt in airports_map.items():
                    d = haversine_distance_km(lat, lon, apt["latitude"], apt["longitude"])
                    if d < min_dist:
                        min_dist = d
                        nearest_apt = apt_code

            crosswind_kts = 0.0
            hazard_score = 0.0

            if nearest_apt and nearest_apt in metar_by_station and nearest_apt in airports_map:
                apt_info = airports_map[nearest_apt]
                metar = metar_by_station[nearest_apt]

                w_speed = self._safe_float(metar.get("wind_speed_kts"), 0.0)
                w_dir = self._safe_float(metar.get("wind_dir_degrees"), 0.0)
                r_hdg = self._safe_float(apt_info.get("primary_runway_heading"), 0.0)
                vis = self._safe_float(metar.get("visibility_statute_miles"), None)

                crosswind_kts = calculate_crosswind_kts(w_speed, w_dir, r_hdg)
                hazard_score, _ = calculate_landing_hazard_index(crosswind_kts, vis, vr)

            emergency = is_emergency_squawk(squawk) or (hazard_score >= 80.0)

            # Normalize recorded timestamp
            rec_at = f.get("recorded_at") or payload.timestamp

            # Deduplicate by icao24 within a batch
            by_icao24[icao24] = FlightTelemetryRecord(
                icao24=icao24,
                callsign=str(f.get("callsign") or "UNKNOWN").strip()[:16],
                origin_country=str(f.get("origin_country") or "Unknown").strip()[:64],
                longitude=lon,
                latitude=lat,
                baro_altitude=alt,
                velocity=vel,
                true_track=track,
                vertical_rate=vr,
                flight_phase=phase[:16],
                nearest_airport=nearest_apt[:8] if (nearest_apt and min_dist < 500.0) else None,
                airport_distance_km=round(min_dist, 2) if min_dist < 500.0 else None,
                runway_crosswind_kts=crosswind_kts,
                landing_hazard_index=hazard_score,
                squawk=squawk,
                emergency_flag=emergency,
                source=str(f.get("source") or payload.source)[:32],
                recorded_at=rec_at
            )

        return list(by_icao24.values())
