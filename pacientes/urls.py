from django.urls import path

from . import views

app_name = "pacientes"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("nuevo/", views.nuevo, name="nuevo"),
    path("duplicados/", views.duplicados, name="duplicados"),
    path("<int:pk>/", views.detalle, name="detalle"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/fusionar/", views.fusionar, name="fusionar"),
    path("api/buscar/", views.api_buscar, name="api_buscar"),
    path("api/similares/", views.api_similares, name="api_similares"),
]
