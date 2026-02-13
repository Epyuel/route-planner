from django.urls import path

from .views import route_with_fuel_plan


urlpatterns = [
    path("route-fuel/", route_with_fuel_plan, name="route-with-fuel-plan"),
]
