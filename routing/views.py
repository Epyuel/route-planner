import json

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .services import ExternalAPIError, build_trip_plan


@csrf_exempt
@require_POST
def route_with_fuel_plan(request: HttpRequest) -> JsonResponse:
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Request body must be valid JSON."}, status=400)

    start = (payload.get("start") or "").strip()
    finish = (payload.get("finish") or "").strip()
    if not start or not finish:
        return JsonResponse(
            {"error": "Both 'start' and 'finish' fields are required."}, status=400
        )

    try:
        plan = build_trip_plan(start=start, finish=finish)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except ExternalAPIError:
        return JsonResponse(
            {"error": "External routing/geocoding service is unavailable."}, status=502
        )

    response_payload = plan.to_dict() if hasattr(plan, "to_dict") else plan
    return JsonResponse(response_payload, status=200)
