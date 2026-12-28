import time
import httpx
from typing import List, Dict, Any
from config.settings import settings
from services.common.logging import setup_logger

CACHE_TTL_SECONDS = 600  # Reuse last good per-hub snapshot for up to 10 min on HTTP 429/timeout

logger = setup_logger("opensky-client")

class OpenSkyClient:
    def __init__(self, timeout: float = 12.0, api_url: str | None = None):
        self.timeout = timeout
        self.api_url = api_url or settings.OPENSKY_API_URL
        self._last_good_by_airport: Dict[str, Dict[str, Any]] = {}

    def fetch_states_for_bbox(
        self,
        client: httpx.Client,
        lamin: float,
        lamax: float,
        lomin: float,
        lomax: float,
        airport_icao: str,
    ) -> tuple[bool, List[Dict[str, Any]]]:
        """Fetch live states for a specific geographic bounding box. Returns (ok, flights)."""
        params = {
            "lamin": lamin,
            "lamax": lamax,
            "lomin": lomin,
            "lomax": lomax
        }
        try:
            resp = client.get(self.api_url, params=params)
            if resp.status_code == 200:
                data = resp.json()
                states = data.get("states") or []
                return True, [self._parse_vector(s) for s in states if s]
            logger.warning("OpenSky returned non-200 status", airport=airport_icao, status_code=resp.status_code)
        except Exception as e:
            logger.warning("OpenSky request failed", airport=airport_icao, error=str(e))
        return False, []

    def fetch_active_flights(self, airports_config: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Fetch flight states across all configured airports with per-hub caching and deduplication."""
        now = time.time()
        by_icao24: Dict[str, Dict[str, Any]] = {}

        with httpx.Client(timeout=self.timeout) as client:
            for apt in airports_config:
                icao = apt["icao"]
                bbox = apt.get("bounding_box")
                if not bbox:
                    continue

                ok, flights = self.fetch_states_for_bbox(
                    client=client,
                    lamin=bbox["lamin"],
                    lamax=bbox["lamax"],
                    lomin=bbox["lomin"],
                    lomax=bbox["lomax"],
                    airport_icao=icao,
                )

                if ok:
                    for f in flights:
                        f["assigned_airport"] = icao
                    self._last_good_by_airport[icao] = {"ts": now, "flights": flights}
                    hub_flights = flights
                else:
                    cached = self._last_good_by_airport.get(icao)
                    if cached and (now - cached["ts"]) <= CACHE_TTL_SECONDS:
                        logger.info("Using cached OpenSky snapshot for hub", airport=icao, count=len(cached["flights"]))
                        hub_flights = cached["flights"]
                    else:
                        hub_flights = []

                for f in hub_flights:
                    icao24 = f.get("icao24")
                    if icao24:
                        by_icao24[icao24] = f

        if by_icao24:
            return list(by_icao24.values())

        logger.warning("No live or cached OpenSky flights available; using fallback generator")
        return self._generate_fallback_flights(airports_config)

    def _parse_vector(self, state: list) -> Dict[str, Any]:
        """Convert OpenSky 18-element state array into structured dict."""
        return {
            "icao24": str(state[0]).strip().lower(),
            "callsign": str(state[1]).strip() if state[1] else "UNKNOWN",
            "origin_country": state[2] or "Unknown",
            "time_position": state[3],
            "last_contact": state[4],
            "longitude": state[5],
            "latitude": state[6],
            "baro_altitude": state[7],
            "on_ground": state[8],
            "velocity": state[9],
            "true_track": state[10],
            "vertical_rate": state[11],
            "squawk": state[14],
            "spi": state[15],
            "position_source": state[16]
        }

    def _generate_fallback_flights(self, airports_config: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Ensures the Viva demonstration never fails even if completely offline."""
        import random
        now = int(time.time())
        fallback = []
        callsigns = ["AAL100", "BAW117", "UAE201", "DLH400", "DAL452", "AFR006", "SIA321", "QFA001"]
        for i, cs in enumerate(callsigns):
            apt = airports_config[i % len(airports_config)]
            lat = apt["latitude"] + random.uniform(-0.4, 0.4)
            lon = apt["longitude"] + random.uniform(-0.4, 0.4)
            vr = random.choice([-4.5, -2.0, 0.0, 3.2])
            squawk = "7700" if i == 1 else "1200"
            fallback.append({
                "icao24": f"sim{i:04d}",
                "callsign": cs,
                "origin_country": apt["country"],
                "time_position": now,
                "last_contact": now,
                "longitude": round(lon, 4),
                "latitude": round(lat, 4),
                "baro_altitude": random.randint(800, 10000),
                "on_ground": False,
                "velocity": round(random.uniform(60.0, 240.0), 1),
                "true_track": round(random.uniform(0.0, 360.0), 1),
                "vertical_rate": vr,
                "squawk": squawk,
                "assigned_airport": apt["icao"]
            })
        return fallback
