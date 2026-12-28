from django.apps import AppConfig


class CuentasConfig(AppConfig):
    name = "cuentas"
    verbose_name = "Usuarios y bitácora"

    def ready(self):
        from django.contrib.auth import get_user_model
        from django.db.models.signals import post_save

        from .models import Perfil

        def crear_perfil(sender, instance, created, **kwargs):
            if created and not kwargs.get("raw"):
                Perfil.objects.get_or_create(usuario=instance)

        post_save.connect(crear_perfil, sender=get_user_model(), weak=False,
                          dispatch_uid="cuentas_crear_perfil")
