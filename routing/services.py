import csv
import difflib
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

from .models import (
    FuelPlanResponse,
    FuelStop,
    GeocodeResult,
    LocationHint,
    RecommendedStation,
    ReverseGeocodeResult,
    RouteResponse,
    RouteResult,
    SelectionStrategy,
    Station,
    TripInputs,
    TripPlanResponse,
)


MAX_RANGE_MILES = 500.0
MPG = 10.0

NOMINATIM_BASE_URL = "https://nominatim.openstreetmap.org"
OSRM_BASE_URL = "https://router.project-osrm.org" 
USER_AGENT = "route-optimizer-api/1.0 (assessment project)"


STATE_NAME_TO_ABBR = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "district of columbia": "DC",
}


class ExternalAPIError(Exception):
    pass


def _normalize_place_text(value: str) -> str:
    cleaned = " ".join((value or "").strip().lower().split())
    replacements = [
        " county",
        " parish",
        " municipality",
        " city",
        " township",
    ]
    for suffix in replacements:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


def _cache_key(prefix: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return f"{prefix}:{hashlib.sha256(raw).hexdigest()}"


def _http_get_json(url: str, params: dict[str, Any]) -> Any:
    query = urlencode(params)
    target = f"{url}?{query}"
    req = Request(target, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=12) as response:
            data = response.read().decode("utf-8")
    except Exception as exc:
        raise ExternalAPIError(f"Failed calling {url}") from exc
    return json.loads(data)


def _normalize_state(value: str) -> str:
    raw = value.strip()
    if not raw:
        return ""
    if len(raw) == 2:
        return raw.upper()
    return STATE_NAME_TO_ABBR.get(raw.lower(), "")


@lru_cache(maxsize=1)
def _load_station_data() -> dict[str, list[Station]]:
    csv_path = Path(settings.BASE_DIR) / "fuel-prices-for-be-assessment.csv"
    by_state: dict[str, list[Station]] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            state = row.get("State", "").strip().upper()
            if not state:
                continue
            try:
                price = float(row["Retail Price"])
            except (KeyError, TypeError, ValueError):
                continue
            station = Station(
                truckstop_id=row.get("OPIS Truckstop ID", "").strip(),
                truckstop_name=row.get("Truckstop Name", "").strip(),
                address=row.get("Address", "").strip(),
                city=row.get("City", "").strip(),
                state=state,
                price=price,
            )
            by_state.setdefault(state, []).append(station)

    for state, stations in by_state.items():
        by_state[state] = sorted(stations, key=lambda station: station.price)
    return by_state


@lru_cache(maxsize=1)
def _load_station_data_by_state_city() -> dict[tuple[str, str], list[Station]]:
    by_state = _load_station_data()
    by_state_city: dict[tuple[str, str], list[Station]] = {}

    for state, stations in by_state.items():
        grouped: dict[str, list[Station]] = {}
        for station in stations:
            city_key = _normalize_place_text(station.city)
            if not city_key:
                continue
            grouped.setdefault(city_key, []).append(station)

        for city_key, city_stations in grouped.items():
            by_state_city[(state, city_key)] = sorted(
                city_stations, key=lambda station: station.price
            )

    return by_state_city


def _cheapest_station_for_state(state: str) -> Station | None:
    data = _load_station_data()
    stations = data.get(state, [])
    if stations:
        return stations[0]
    return None


@lru_cache(maxsize=1)
def _global_cheapest_station() -> Station:
    all_stations = [
        station for stations in _load_station_data().values() for station in stations
    ]
    return sorted(all_stations, key=lambda station: station.price)[0]


def _choose_station_for_area(
    city_or_area: str, state: str
) -> tuple[Station, SelectionStrategy]:
    by_state_city = _load_station_data_by_state_city()
    city_key = _normalize_place_text(city_or_area)

    if state and city_key:
        exact = by_state_city.get((state, city_key))
        if exact:
            return exact[0], "city_exact"

        state_cities = [key[1] for key in by_state_city.keys() if key[0] == state]
        if state_cities:
            close = difflib.get_close_matches(city_key, state_cities, n=1, cutoff=0.72)
            if close:
                return by_state_city[(state, close[0])][0], "city_fuzzy"

    state_station = _cheapest_station_for_state(state)
    if state_station:
        return state_station, "state_cheapest"

    return _global_cheapest_station(), "global_cheapest"


def geocode_us_location(query: str) -> GeocodeResult:
    key = _cache_key("geocode", {"q": query.strip().lower()})
    cached = cache.get(key)
    if cached:
        return cached

    payload = _http_get_json(
        f"{NOMINATIM_BASE_URL}/search",
        {
            "q": query,
            "format": "jsonv2",
            "limit": 1,
            "addressdetails": 1,
            "countrycodes": "us",
        },
    )
    if not payload:
        raise ValueError(f"Location not found in USA: {query}")

    first = payload[0]
    result = GeocodeResult(
        lat=float(first["lat"]),
        lon=float(first["lon"]),
        display_name=first.get("display_name", query),
        address=first.get("address", {}),
    )
    cache.set(key, result)
    return result


def reverse_geocode_us(lat: float, lon: float) -> ReverseGeocodeResult:
    key = _cache_key("reverse_geocode", {"lat": round(lat, 5), "lon": round(lon, 5)})
    cached = cache.get(key)
    if cached:
        return cached

    payload = _http_get_json(
        f"{NOMINATIM_BASE_URL}/reverse",
        {
            "lat": lat,
            "lon": lon,
            "format": "jsonv2",
            "zoom": 10,
            "addressdetails": 1,
        },
    )
    address = payload.get("address", {})
    result = ReverseGeocodeResult(
        city=address.get("city")
        or address.get("town")
        or address.get("village")
        or address.get("county")
        or "",
        state=_normalize_state(address.get("state", "")),
        country_code=address.get("country_code", "").upper(),
    )
    cache.set(key, result)
    return result


def fetch_route(
    start_lon: float, start_lat: float, end_lon: float, end_lat: float
) -> RouteResult:
    key = _cache_key(
        "route",
        {
            "start_lon": round(start_lon, 6),
            "start_lat": round(start_lat, 6),
            "end_lon": round(end_lon, 6),
            "end_lat": round(end_lat, 6),
        },
    )
    cached = cache.get(key)
    if cached:
        return cached

    coordinates = f"{start_lon},{start_lat};{end_lon},{end_lat}"
    payload = _http_get_json(
        f"{OSRM_BASE_URL}/route/v1/driving/{coordinates}",
        {
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
        },
    )
    routes = payload.get("routes", [])
    if not routes:
        raise ValueError("Could not find a drivable route for these locations.")

    selected = routes[0]
    result = RouteResult(
        distance_miles=selected["distance"] * 0.000621371,
        duration_hours=selected["duration"] / 3600.0,
        geometry=selected["geometry"],
    )
    cache.set(key, result)
    return result


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_miles = 3958.7613
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return radius_miles * c


def _route_mile_markers(route_coordinates: list[list[float]]) -> list[float]:
    markers = [0.0]
    total = 0.0
    for idx in range(1, len(route_coordinates)):
        prev_lon, prev_lat = route_coordinates[idx - 1]
        lon, lat = route_coordinates[idx]
        total += _haversine_miles(prev_lat, prev_lon, lat, lon)
        markers.append(total)
    return markers


def _point_at_mile(
    route_coordinates: list[list[float]], mile_markers: list[float], target_mile: float
) -> tuple[float, float]:
    if target_mile <= 0:
        lon, lat = route_coordinates[0]
        return lat, lon
    if target_mile >= mile_markers[-1]:
        lon, lat = route_coordinates[-1]
        return lat, lon

    for idx in range(1, len(mile_markers)):
        prev_mile = mile_markers[idx - 1]
        next_mile = mile_markers[idx]
        if next_mile >= target_mile:
            segment = next_mile - prev_mile
            ratio = 0.0 if segment == 0 else (target_mile - prev_mile) / segment
            prev_lon, prev_lat = route_coordinates[idx - 1]
            next_lon, next_lat = route_coordinates[idx]
            lat = prev_lat + (next_lat - prev_lat) * ratio
            lon = prev_lon + (next_lon - prev_lon) * ratio
            return lat, lon

    lon, lat = route_coordinates[-1]
    return lat, lon


def build_trip_plan(start: str, finish: str) -> TripPlanResponse:
    start_geo = geocode_us_location(start)
    finish_geo = geocode_us_location(finish)

    route = fetch_route(
        start_lon=start_geo.lon,
        start_lat=start_geo.lat,
        end_lon=finish_geo.lon,
        end_lat=finish_geo.lat,
    )
    route_coordinates = route.geometry["coordinates"]
    distance_miles = route.distance_miles
    mile_markers = _route_mile_markers(route_coordinates)

    leg_start_miles = []
    marker = 0.0
    while marker < distance_miles:
        leg_start_miles.append(marker)
        marker += MAX_RANGE_MILES

    fuel_stops = []
    total_cost = 0.0
    remaining = distance_miles

    for idx, leg_start_mile in enumerate(leg_start_miles, start=1):
        leg_distance = min(MAX_RANGE_MILES, remaining)
        leg_gallons = leg_distance / MPG
        stop_lat, stop_lon = _point_at_mile(route_coordinates, mile_markers, leg_start_mile)
        area = reverse_geocode_us(stop_lat, stop_lon)

        station, strategy = _choose_station_for_area(city_or_area=area.city, state=area.state)
        leg_cost = leg_gallons * station.price
        total_cost += leg_cost
        remaining -= leg_distance

        fuel_stops.append(
            FuelStop(
                stop_number=idx,
                mile_marker=round(leg_start_mile, 2),
                location_hint=LocationHint(
                    lat=round(stop_lat, 6),
                    lon=round(stop_lon, 6),
                    city_or_area=area.city,
                    state=area.state,
                ),
                recommended_station=RecommendedStation(
                    truckstop_id=station.truckstop_id,
                    name=station.truckstop_name,
                    address=station.address,
                    city=station.city,
                    state=station.state,
                    price_per_gallon_usd=round(station.price, 4),
                    selection_strategy=strategy,
                ),
                gallons_to_buy=round(leg_gallons, 3),
                estimated_leg_cost_usd=round(leg_cost, 2),
            )
        )

    return TripPlanResponse(
        inputs=TripInputs(
            start=start,
            finish=finish,
            vehicle_range_miles=MAX_RANGE_MILES,
            vehicle_mpg=MPG,
        ),
        route=RouteResponse(
            distance_miles=round(distance_miles, 2),
            duration_hours=round(route.duration_hours, 2),
            geometry_geojson=route.geometry,
        ),
        fuel_plan=FuelPlanResponse(
            stops=fuel_stops,
            total_gallons=round(distance_miles / MPG, 3),
            estimated_total_cost_usd=round(total_cost, 2),
        ),
    )
