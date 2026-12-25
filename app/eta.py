"""Distance and delivery time. ETA = prep time + travel time, nothing else added."""
import math

EARTH_RADIUS_KM = 6371.0
SPEED_KMH = 20.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance between two points on Earth, in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def eta_breakdown(distance_km: float, prep_minutes: int) -> dict:
    """Prep time plus travel at 20 km/h. The minutes are rounded once, at the end."""
    exact_travel = distance_km / SPEED_KMH * 60
    travel_min = math.floor(exact_travel + 0.5)  # round half up
    return {
        "distance_km": round(distance_km, 2),  # for display only
        "prep_min": prep_minutes,
        "travel_min": travel_min,
        "eta_min": prep_minutes + travel_min,
    }


def eta(user_lat: float, user_lng: float, rest_lat: float, rest_lng: float, prep_minutes: int) -> dict:
    return eta_breakdown(haversine_km(user_lat, user_lng, rest_lat, rest_lng), prep_minutes)
