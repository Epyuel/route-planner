import json
from unittest.mock import patch

from django.test import Client, TestCase

from routing.models import Station
from routing.services import _choose_station_for_area


class RouteFuelApiTests(TestCase):
    def setUp(self) -> None:
        self.client = Client()

    def test_requires_start_and_finish(self) -> None:
        response = self.client.post(
            "/api/route-fuel/",
            data=json.dumps({"start": "New York, NY"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    @patch("routing.views.build_trip_plan")
    def test_returns_plan(self, mock_build_trip_plan) -> None:
        mock_build_trip_plan.return_value = {
            "route": {"distance_miles": 10},
            "fuel_plan": {"estimated_total_cost_usd": 5.5},
        }

        response = self.client.post(
            "/api/route-fuel/",
            data=json.dumps({"start": "Dallas, TX", "finish": "Austin, TX"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["route"]["distance_miles"], 10)


class StationSelectionTests(TestCase):
    @patch("routing.services._global_cheapest_station")
    @patch("routing.services._cheapest_station_for_state")
    @patch("routing.services._load_station_data_by_state_city")
    def test_city_exact_strategy(
        self,
        mock_by_state_city,
        mock_cheapest_state,
        mock_global_cheapest,
    ) -> None:
        dallas_station = Station(
            truckstop_id="1",
            truckstop_name="Dallas Fuel",
            address="A",
            city="Dallas",
            state="TX",
            price=3.1,
        )
        mock_by_state_city.return_value = {("TX", "dallas"): [dallas_station]}
        mock_cheapest_state.return_value = None
        mock_global_cheapest.return_value = dallas_station

        station, strategy = _choose_station_for_area("Dallas", "TX")
        self.assertEqual(station.truckstop_id, "1")
        self.assertEqual(strategy, "city_exact")

    @patch("routing.services._global_cheapest_station")
    @patch("routing.services._cheapest_station_for_state")
    @patch("routing.services._load_station_data_by_state_city")
    def test_city_fuzzy_strategy(
        self,
        mock_by_state_city,
        mock_cheapest_state,
        mock_global_cheapest,
    ) -> None:
        dallas_station = Station(
            truckstop_id="2",
            truckstop_name="Dallas Fuzzy",
            address="B",
            city="Dallas",
            state="TX",
            price=2.9,
        )
        mock_by_state_city.return_value = {("TX", "dallas"): [dallas_station]}
        mock_cheapest_state.return_value = None
        mock_global_cheapest.return_value = dallas_station

        station, strategy = _choose_station_for_area("Dallass", "TX")
        self.assertEqual(station.truckstop_id, "2")
        self.assertEqual(strategy, "city_fuzzy")
