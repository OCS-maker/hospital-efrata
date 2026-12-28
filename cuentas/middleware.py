import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect, resolve_url

CABECERA_AUTOMATICA = "X-Consulta-Automatica"


def es_peticion_api(request) -> bool:
    return (
        request.headers.get(CABECERA_AUTOMATICA) == "1"
        or "application/json" in request.headers.get("Accept", "")
    )


class SesionInactivaMiddleware:
    """Cierra la sesión después de un tiempo sin actividad.

    Las consultas automáticas de las pantallas (la cola de caja que se refresca
    sola) no cuentan como actividad: si nadie toca el equipo, la sesión expira.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        limite = settings.EFRATA_MINUTOS_INACTIVIDAD * 60
        if user is not None and user.is_authenticated and limite:
            ahora = int(time.time())
            ultima = request.session.get("ultima_actividad", ahora)
            if ahora - ultima > limite:
                logout(request)
                if es_peticion_api(request):
                    return JsonResponse({"error": "sesion_expirada"}, status=401)
                return redirect(resolve_url(settings.LOGIN_URL) + "?inactividad=1")
            automatica = request.headers.get(CABECERA_AUTOMATICA) == "1"
            if not automatica and ahora - request.session.get("ultima_actividad", 0) > 30:
                request.session["ultima_actividad"] = ahora
        return self.get_response(request)


class SitioPrivadoMiddleware:
    """Evita que buscadores indexen el sistema y que el navegador guarde páginas con datos de pacientes."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow, noarchive")
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            response.headers["Cache-Control"] = "no-store"
        return response
