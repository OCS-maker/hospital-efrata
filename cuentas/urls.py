from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "cuentas"

urlpatterns = [
    path("entrar/", views.EntrarView.as_view(), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("contrasena/", views.CambiarContrasenaView.as_view(), name="cambiar_contrasena"),
    path("bitacora/", views.bitacora, name="bitacora"),
]
