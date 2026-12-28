from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.paginator import Paginator
from django.dispatch import receiver
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from . import roles
from .forms import EntrarForm
from .models import Bitacora, registrar


class EntrarView(auth_views.LoginView):
    template_name = "cuentas/entrar.html"
    authentication_form = EntrarForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["por_inactividad"] = self.request.GET.get("inactividad") == "1"
        return ctx


class CambiarContrasenaView(auth_views.PasswordChangeView):
    template_name = "cuentas/cambiar_contrasena.html"
    success_url = reverse_lazy("inicio")

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        registrar(self.request, "CONTRASENA", "Cambió su contraseña.")
        from django.contrib import messages
        messages.success(self.request, "Tu contraseña se cambió correctamente.")
        return respuesta


@receiver(user_logged_in)
def _al_entrar(sender, request, user, **kwargs):
    registrar(request, "ENTRADA", f"Inició sesión {user.get_username()}.")


@receiver(user_login_failed)
def _al_fallar(sender, credentials, request=None, **kwargs):
    nombre = (credentials or {}).get("username", "")
    if request is not None:
        registrar(request, "ENTRADA_FALLIDA", f"Intento fallido con el usuario «{nombre}».")


def inicio(request):
    """Lleva a cada persona a la pantalla de su rol."""
    user = request.user
    if user.has_perm(roles.P_REGISTRAR):
        return redirect("operacion:recepcion")
    if user.has_perm(roles.P_COBRAR):
        return redirect("operacion:caja")
    if user.has_perm(roles.P_CONCENTRADO):
        return redirect("operacion:concentrado")
    if user.has_perm(roles.P_VER_PACIENTES):
        return redirect("pacientes:lista")
    return render(request, "cuentas/sin_rol.html", status=403)


@permission_required(roles.P_BITACORA, raise_exception=True)
def bitacora(request):
    movimientos = Bitacora.objects.select_related("usuario")
    accion = request.GET.get("accion", "").strip()
    texto = request.GET.get("q", "").strip()
    if accion:
        movimientos = movimientos.filter(accion=accion)
    if texto:
        movimientos = movimientos.filter(descripcion__icontains=texto)
    pagina = Paginator(movimientos, 50).get_page(request.GET.get("pagina"))
    acciones = Bitacora.objects.order_by("accion").values_list("accion", flat=True).distinct()
    return render(request, "cuentas/bitacora.html", {
        "pagina": pagina, "acciones": acciones, "accion": accion, "q": texto,
    })
