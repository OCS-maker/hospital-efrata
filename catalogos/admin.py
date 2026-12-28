from django.contrib import admin

from .models import (
    ConfiguracionHospital, Contador, Empresa, Especialidad, Estudio, Medico, Recomendacion,
)


@admin.register(Especialidad)
class EspecialidadAdmin(admin.ModelAdmin):
    list_display = ("nombre", "orden", "activo")
    list_editable = ("orden", "activo")
    search_fields = ("nombre",)


@admin.register(Medico)
class MedicoAdmin(admin.ModelAdmin):
    list_display = ("clave", "nombre", "areas", "es_proveedor_externo", "activo")
    list_filter = ("activo", "es_proveedor_externo", "especialidades")
    search_fields = ("clave", "nombre")
    filter_horizontal = ("especialidades",)

    @admin.display(description="Áreas")
    def areas(self, obj):
        return ", ".join(e.nombre for e in obj.especialidades.all())


@admin.register(Estudio)
class EstudioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "especialidad", "precio", "honorario_medico", "costo_externo", "activo")
    list_filter = ("especialidad", "activo")
    list_editable = ("precio", "honorario_medico", "activo")
    search_fields = ("nombre", "clave")
    autocomplete_fields = ("medico_sugerido", "proveedor_externo")
    fieldsets = (
        (None, {"fields": ("especialidad", "clave", "nombre", "precio", "activo")}),
        ("Médico y costos", {"fields": ("medico_sugerido", "honorario_medico", "proveedor_externo", "costo_externo")}),
        ("Para el paciente", {"fields": ("preparacion", "tiempo_entrega")}),
    )


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "activo")
    list_filter = ("tipo", "activo")
    search_fields = ("nombre",)


@admin.register(Recomendacion)
class RecomendacionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")
    list_editable = ("activo",)


@admin.register(ConfiguracionHospital)
class ConfiguracionAdmin(admin.ModelAdmin):
    fieldsets = (
        ("Datos del pase", {"fields": ("nombre", "direccion", "telefonos", "rfc", "whatsapp_facturacion", "url_facturacion", "leyenda_pase")}),
        ("Turnos", {"fields": ("inicio_turno_1", "inicio_turno_2", "inicio_turno_3")}),
        ("Caja", {"fields": ("descuento_maximo_caja",)}),
    )

    def has_add_permission(self, request):
        return not ConfiguracionHospital.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Contador)
class ContadorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "siguiente")
    readonly_fields = ("nombre",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "Hospital Efrata · Administración"
admin.site.site_title = "Hospital Efrata"
admin.site.index_title = "Catálogos, usuarios y configuración"
admin.site.site_url = "/"
