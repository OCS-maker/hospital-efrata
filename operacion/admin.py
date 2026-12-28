from django.contrib import admin

from .models import ConceptoPase, CorteCaja, Factura, MovimientoCaja, Pago, Pase, Registro


class SoloLectura(admin.ModelAdmin):
    """El dinero se mueve desde las pantallas del sistema, que validan y dejan bitácora."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PaseInline(admin.TabularInline):
    model = Pase
    fields = ("folio", "especialidad", "medico", "concepto", "total", "pagado", "estado", "honorario_estado")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True


@admin.register(Registro)
class RegistroAdmin(SoloLectura):
    list_display = ("numero", "paciente", "fecha", "turno", "recepcionista", "estado")
    list_filter = ("estado", "fecha", "turno")
    search_fields = ("paciente__nombre_normalizado", "=paciente__id")
    inlines = [PaseInline]


class ConceptoInline(admin.TabularInline):
    model = ConceptoPase
    extra = 0
    can_delete = False
    readonly_fields = ("estudio", "descripcion", "precio", "honorario", "costo_externo")


class PagoInline(admin.TabularInline):
    model = Pago
    extra = 0
    can_delete = False
    readonly_fields = ("metodo", "monto", "referencia", "cajero", "fecha", "turno", "corte", "cancelado")


@admin.register(Pase)
class PaseAdmin(SoloLectura):
    list_display = ("folio", "registro", "especialidad", "medico", "concepto", "total", "estado", "honorario_estado")
    list_filter = ("estado", "honorario_estado", "especialidad", "medico")
    search_fields = ("=folio", "concepto", "registro__paciente__nombre_normalizado")
    inlines = [ConceptoInline, PagoInline]


@admin.register(Pago)
class PagoAdmin(SoloLectura):
    list_display = ("creado", "pase", "metodo", "monto", "cajero", "fecha", "turno", "corte", "cancelado")
    list_filter = ("metodo", "fecha", "turno", "cancelado")


@admin.register(CorteCaja)
class CorteAdmin(SoloLectura):
    list_display = ("fecha", "turno", "realizado_por", "efectivo_esperado", "efectivo_contado", "diferencia")
    list_filter = ("fecha", "turno")


@admin.register(MovimientoCaja)
class MovimientoAdmin(SoloLectura):
    list_display = ("creado", "concepto", "monto", "usuario", "fecha", "turno", "corte")


@admin.register(Factura)
class FacturaAdmin(SoloLectura):
    list_display = ("__str__", "rfc", "razon_social", "total", "estado", "creado")
    list_filter = ("estado", "serie")
    search_fields = ("rfc", "razon_social", "numero")
