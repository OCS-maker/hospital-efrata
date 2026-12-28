from django.contrib import admin

from .models import Paciente


@admin.register(Paciente)
class PacienteAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre_completo", "fecha_nacimiento", "telefono", "municipio", "empresa", "activo")
    list_filter = ("activo", "empresa", "sexo")
    search_fields = ("=id", "nombre_normalizado", "telefono", "curp")
    readonly_fields = ("nombre_completo", "clave_fonetica", "fecha_aviso_privacidad", "creado_por", "creado", "actualizado", "fusionado_en")
    fieldsets = (
        ("Identidad", {"fields": ("nombre", "apellido_paterno", "apellido_materno", "fecha_nacimiento", "sexo", "curp", "tutor")}),
        ("Contacto", {"fields": ("telefono", "telefono_2", "email")}),
        ("Domicilio", {"fields": ("calle_numero", "colonia", "municipio", "codigo_postal", "referencia")}),
        ("Empresa y seguro", {"fields": ("empresa", "aseguradora", "titular", "recomendacion")}),
        ("Control", {"fields": ("acepta_aviso_privacidad", "fecha_aviso_privacidad", "observaciones", "activo", "fusionado_en", "nombre_completo", "clave_fonetica", "creado_por", "creado", "actualizado")}),
    )

    def has_delete_permission(self, request, obj=None):
        # El historial depende del paciente: se desactiva o se fusiona, nunca se borra.
        return False
