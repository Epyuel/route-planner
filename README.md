# Route Optimizer API (Django)

Backend API that:
- Accepts a USA `start` and `finish` location.
- Fetches a driving route.
- Calculates fuel-up stops for a max vehicle range of 500 miles.
- Recommends cost-effective fuel stations from `fuel-prices-for-be-assessment.csv`.
- Returns total estimated fuel spend at 10 MPG.

## Stack
- Django 5.2.6
- Routing API: OSRM (free public API)
- Geocoding API: OpenStreetMap Nominatim (free public API)

## Run
```powershell
python manage.py migrate
python manage.py runserver
```

## Endpoint
`POST /api/route-fuel/`

Request body:
```json
{
  "start": "Dallas, TX",
  "finish": "Phoenix, AZ"
}
```

Response includes:
- Route distance/duration
- GeoJSON route geometry (to render map in frontend)
- Recommended fuel stops
- Estimated total gallons and cost

## Notes on API-call minimization
- One routing call per unique start/finish pair (OSRM), cached.
- Geocoding and reverse-geocoding results are cached in Django LocMem cache.
- Repeated requests for same or nearby points avoid repeated external API calls.
