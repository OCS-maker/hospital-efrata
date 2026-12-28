from django.urls import path

from .views import caja, corte, facturas, recepcion, reportes

app_name = "operacion"

urlpatterns = [
    # Recepción
    path("recepcion/", recepcion.recepcion, name="recepcion"),
    path("recepcion/api/registrar/", recepcion.api_registrar, name="api_registrar"),
    path("recepcion/api/hoy/", recepcion.api_hoy, name="api_hoy"),
    path("registro/<int:pk>/", recepcion.registro_detalle, name="registro_detalle"),
    path("registro/<int:pk>/cancelar/", recepcion.cancelar_registro, name="cancelar_registro"),
    # Caja
    path("caja/", caja.caja, name="caja"),
    path("caja/api/cola/", caja.api_cola, name="api_cola"),
    path("caja/registro/<int:pk>/", caja.detalle, name="caja_detalle"),
    path("caja/registro/<int:pk>/cobrar/", caja.cobrar, name="cobrar"),
    path("caja/registro/<int:pk>/pases/", caja.imprimir_registro, name="imprimir_registro"),
    path("caja/pase/<int:pk>/cancelar/", caja.cancelar_pase, name="cancelar_pase"),
    path("caja/api/impresion/", caja.api_impresion, name="api_impresion"),
    # Corte
    path("corte/", corte.corte, name="corte"),
    path("corte/cerrar/", corte.cerrar, name="cerrar_corte"),
    path("corte/<int:pk>/", corte.detalle, name="corte_detalle"),
    # Cuentas
    path("concentrado/", reportes.concentrado, name="concentrado"),
    path("concentrado/excel/", reportes.concentrado_excel, name="concentrado_excel"),
    path("honorarios/", reportes.honorarios, name="honorarios"),
    path("facturas/", facturas.facturas, name="facturas"),
    path("facturas/<int:pk>/emitir/", facturas.emitir, name="emitir_factura"),
    path("facturas/<int:pk>/cancelar/", facturas.cancelar, name="cancelar_factura"),
]
