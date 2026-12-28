from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme


def volver(request, defecto, *args, **kwargs):
    """Redirige a ?siguiente= solo si apunta a este mismo sistema."""
    destino = request.POST.get("siguiente") or request.GET.get("siguiente") or ""
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(destino)
    return redirect(defecto, *args, **kwargs)
