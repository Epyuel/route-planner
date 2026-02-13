from dataclasses import asdict, dataclass
from typing import Any, Literal


SelectionStrategy = Literal[
    "city_exact",
    "city_fuzzy",
    "state_cheapest",
    "global_cheapest",
]


@dataclass(frozen=True)
class Station:
    truckstop_id: str
    truckstop_name: str
    address: str
    city: str
    state: str
    price: float


@dataclass(frozen=True)
class GeocodeResult:
    lat: float
    lon: float
    display_name: str
    address: dict[str, Any]


@dataclass(frozen=True)
class ReverseGeocodeResult:
    city: str
    state: str
    country_code: str


@dataclass(frozen=True)
class RouteResult:
    distance_miles: float
    duration_hours: float
    geometry: dict[str, Any]


@dataclass(frozen=True)
class TripInputs:
    start: str
    finish: str
    vehicle_range_miles: float
    vehicle_mpg: float


@dataclass(frozen=True)
class LocationHint:
    lat: float
    lon: float
    city_or_area: str
    state: str


@dataclass(frozen=True)
class RecommendedStation:
    truckstop_id: str
    name: str
    address: str
    city: str
    state: str
    price_per_gallon_usd: float
    selection_strategy: SelectionStrategy


@dataclass(frozen=True)
class FuelStop:
    stop_number: int
    mile_marker: float
    location_hint: LocationHint
    recommended_station: RecommendedStation
    gallons_to_buy: float
    estimated_leg_cost_usd: float


@dataclass(frozen=True)
class RouteResponse:
    distance_miles: float
    duration_hours: float
    geometry_geojson: dict[str, Any]


@dataclass(frozen=True)
class FuelPlanResponse:
    stops: list[FuelStop]
    total_gallons: float
    estimated_total_cost_usd: float


@dataclass(frozen=True)
class TripPlanResponse:
    inputs: TripInputs
    route: RouteResponse
    fuel_plan: FuelPlanResponse

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
