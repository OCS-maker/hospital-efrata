from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache

MINUTOS_BLOQUEO = 15


def _llave(request, usuario: str) -> str:
    ip = request.META.get("REMOTE_ADDR", "") if request else ""
    return f"login-fallos:{ip}:{(usuario or '').strip().lower()}"


class EntrarForm(AuthenticationForm):
    """Inicio de sesión con bloqueo temporal tras varios intentos fallidos."""

    error_messages = {
        "invalid_login": "Usuario o contraseña incorrectos. Revisa mayúsculas y vuelve a intentar.",
        "inactive": "Esta cuenta está desactivada. Pide a administración que la revise.",
        "bloqueado": (
            "Demasiados intentos fallidos. Espera %(minutos)s minutos o pide a "
            "administración que revise tu cuenta."
        ),
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}
        )
        self.fields["password"].widget.attrs.update({"autocomplete": "current-password"})

    def clean(self):
        usuario = self.cleaned_data.get("username", "")
        llave = _llave(self.request, usuario)
        fallos = cache.get(llave, 0)
        if fallos >= settings.EFRATA_INTENTOS_LOGIN:
            raise forms.ValidationError(
                self.error_messages["bloqueado"], code="bloqueado",
                params={"minutos": MINUTOS_BLOQUEO},
            )
        try:
            datos = super().clean()
        except forms.ValidationError:
            cache.set(llave, fallos + 1, MINUTOS_BLOQUEO * 60)
            raise
        cache.delete(llave)
        return datos
