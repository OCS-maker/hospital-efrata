from django.conf import settings
from django.db import models


class Perfil(models.Model):
    """Datos del trabajador que se imprimen en el pase (p. ej. la clave LRO)."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil"
    )
    clave = models.CharField(
        "clave", max_length=8, blank=True,
        help_text="Iniciales que aparecen en el pase y en el concentrado, p. ej. LRO.",
    )

    class Meta:
        verbose_name = "perfil"
        verbose_name_plural = "perfiles"

    def __str__(self):
        return self.clave or self.usuario.get_username()

    def save(self, *args, **kwargs):
        self.clave = (self.clave or "").strip().upper()
        if not self.clave:
            self.clave = clave_sugerida(self.usuario)
        super().save(*args, **kwargs)


def clave_sugerida(usuario) -> str:
    partes = f"{usuario.first_name} {usuario.last_name}".split()
    if partes:
        return "".join(p[0] for p in partes)[:4].upper()
    return usuario.get_username()[:4].upper()


def clave_de(usuario) -> str:
    if usuario is None:
        return ""
    perfil = getattr(usuario, "perfil", None)
    return perfil.clave if perfil and perfil.clave else clave_sugerida(usuario)


class Bitacora(models.Model):
    """Registro de quién hizo qué y cuándo. No se edita ni se borra desde el sistema."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    accion = models.CharField(max_length=40, db_index=True)
    descripcion = models.TextField()
    modelo = models.CharField(max_length=60, blank=True)
    objeto_id = models.CharField(max_length=40, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "movimiento de bitácora"
        verbose_name_plural = "bitácora"

    def __str__(self):
        return f"{self.creado:%d/%m/%Y %H:%M} {self.accion}"


def registrar(actor, accion: str, descripcion: str, objeto=None):
    """Guarda un movimiento en la bitácora. `actor` puede ser un request o un usuario."""
    request = actor if hasattr(actor, "META") else None
    usuario = getattr(actor, "user", actor) if request else actor
    if usuario is not None and not getattr(usuario, "is_authenticated", False):
        usuario = None
    ip = None
    if request is not None:
        ip = request.META.get("REMOTE_ADDR") or None
    return Bitacora.objects.create(
        usuario=usuario,
        accion=accion,
        descripcion=descripcion[:2000],
        modelo=objeto._meta.label if objeto is not None else "",
        objeto_id=str(objeto.pk) if objeto is not None else "",
        ip=ip,
    )
