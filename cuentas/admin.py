from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import Bitacora, Perfil

User = get_user_model()


class PerfilInline(admin.StackedInline):
    model = Perfil
    can_delete = False
    verbose_name_plural = "Clave para pases"


admin.site.unregister(User)


@admin.register(User)
class UsuarioAdmin(UserAdmin):
    inlines = [PerfilInline]
    list_display = ("username", "first_name", "last_name", "clave", "roles", "is_active")
    list_filter = ("is_active", "groups")

    @admin.display(description="Clave")
    def clave(self, obj):
        perfil = getattr(obj, "perfil", None)
        return perfil.clave if perfil else ""

    @admin.display(description="Roles")
    def roles(self, obj):
        return ", ".join(obj.groups.values_list("name", flat=True))


@admin.register(Bitacora)
class BitacoraAdmin(admin.ModelAdmin):
    list_display = ("creado", "usuario", "accion", "descripcion", "ip")
    list_filter = ("accion",)
    search_fields = ("descripcion", "usuario__username")
    date_hierarchy = "creado"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
