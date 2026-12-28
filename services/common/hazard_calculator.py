import math
from typing import Tuple, Optional, Dict

EARTH_RADIUS_KM = 6371.0

def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two points in kilometers."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))

    return round(EARTH_RADIUS_KM * c, 2)

def calculate_flight_phase(vertical_rate: Optional[float]) -> str:
    """Classify flight vertical movement phase."""
    if vertical_rate is None:
        return "CRUISING"
    if vertical_rate > 2.5:
        return "CLIMBING"
    elif vertical_rate < -2.5:
        return "DESCENDING"
    return "CRUISING"

def calculate_crosswind_kts(wind_speed_kts: float, wind_dir_deg: float, runway_heading_deg: float) -> float:
    """
    Calculate the perpendicular crosswind component in knots.
    Crosswind = Wind Speed * |sin(Wind Direction - Runway Heading)|
    """
    angle_diff = math.radians(wind_dir_deg - runway_heading_deg)
    crosswind = wind_speed_kts * abs(math.sin(angle_diff))
    return round(crosswind, 1)

def calculate_landing_hazard_index(
    crosswind_kts: float,
    visibility_statute_miles: Optional[float],
    vertical_rate: Optional[float]
) -> Tuple[float, str]:
    """
    Calculate 0-100 composite Landing Hazard Index.
    - Crosswind component contributes up to 50 points
    - Low visibility contributes up to 30 points
    - Excessive descent rate contributes up to 20 points
    """
    # Crosswind weight: 30 kts crosswind = 50 pts
    cw_pts = min(50.0, (max(0.0, crosswind_kts) / 30.0) * 50.0)

    # Visibility weight: 10 SM is normal, < 1 SM is severe
    vis = 10.0 if visibility_statute_miles is None else min(10.0, max(0.0, visibility_statute_miles))
    vis_pts = ((10.0 - vis) / 10.0) * 30.0

    # Vertical descent rate weight: > 15 m/s (~3000 ft/min) descent = 20 pts
    vr_pts = 0.0
    if vertical_rate is not None and vertical_rate < 0:
        vr_pts = min(20.0, (abs(vertical_rate) / 15.0) * 20.0)

    total_score = round(min(100.0, cw_pts + vis_pts + vr_pts), 1)

    if total_score >= 70.0:
        level = "SEVERE"
    elif total_score >= 35.0:
        level = "CAUTION"
    else:
        level = "NORMAL"

    return total_score, level

def is_emergency_squawk(squawk: Optional[str]) -> bool:
    """Check standard aviation emergency squawk codes."""
    if not squawk:
        return False
    # 7700 = General Emergency, 7600 = Radio Loss, 7500 = Hijack
    return str(squawk).strip() in {"7700", "7600", "7500"}
