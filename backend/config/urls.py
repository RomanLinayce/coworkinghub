from django.http import HttpResponse
from django.urls import path


def home(request):
    return HttpResponse(
        "<h1>CoworkingHub</h1>"
        "<p>Система бронирования рабочих мест</p>"
    )


urlpatterns = [
    path("", home),
]