from bookings import client
from resources import catalog
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from accounts import cabinets

urlpatterns = [
    path("staff/<slug:name>/<int:pk>/", cabinets.action, name="staff_action"),
    path("reserve/<int:pk>/", client.create, name="reserve"),
    path("cancel/<int:pk>/", client.cancel, name="cancel"),
    path("catalog/", catalog.index, name="catalog"),
    path("spaces/<int:number>.jpg", catalog.photo, name="space_photo"),
    path("", cabinets.home, name="home"),
    path("login/", LoginView.as_view(template_name="accounts/login.html",
                                     redirect_authenticated_user=True), name="login"),
    path("logout/", LogoutView.as_view(next_page="login"), name="logout"),
    path("cabinet/<slug:role>/", cabinets.dashboard, name="dashboard"),
]
