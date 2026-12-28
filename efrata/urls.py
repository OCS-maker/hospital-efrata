from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.urls import include, path

from cuentas import views as cuentas_views


@login_not_required
def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")


urlpatterns = [
    path("", cuentas_views.inicio, name="inicio"),
    path("robots.txt", robots),
    path("cuenta/", include("cuentas.urls")),
    path("pacientes/", include("pacientes.urls")),
    path("", include("operacion.urls")),
    path("admin/", admin.site.urls),
]

handler403 = "cuentas.errores.prohibido"
handler404 = "cuentas.errores.no_encontrado"
