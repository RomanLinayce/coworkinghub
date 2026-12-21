from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from accounts import cabinets

urlpatterns = [
    path("", cabinets.home, name="home"),
    path("login/", LoginView.as_view(template_name="accounts/login.html",
                                     redirect_authenticated_user=True), name="login"),
    path("logout/", LogoutView.as_view(next_page="login"), name="logout"),
    path("cabinet/<slug:role>/", cabinets.dashboard, name="dashboard"),
]
