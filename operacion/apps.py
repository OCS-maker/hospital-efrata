from django.apps import AppConfig


class OperacionConfig(AppConfig):
    name = "operacion"
    verbose_name = "Recepción, caja y cuentas"

    def ready(self):
        from django.db.models.signals import post_migrate

        from cuentas.roles import sincronizar_roles

        # Se conecta a la última app para que todos los permisos ya existan.
        post_migrate.connect(sincronizar_roles, sender=self, dispatch_uid="sincronizar_roles")
