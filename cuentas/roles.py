"""
Roles del sistema y los permisos que recibe cada uno.

Los grupos se sincronizan automáticamente después de cada `migrate`
(ver operacion/apps.py). Para cambiar lo que puede hacer un rol, edita este
archivo y vuelve a correr `python manage.py migrate`.
"""

RECEPCION = "Recepción"
CAJA = "Caja"
CIERRE = "Cierre y facturación"
CONTABILIDAD = "Contabilidad"
ADMINISTRACION = "Administración"

# Permisos propios del sistema (app_label.codename).
P_REGISTRAR = "operacion.registrar_paciente"
P_COBRAR = "operacion.cobrar"
P_CANCELAR = "operacion.cancelar_servicio"
P_CIERRE = "operacion.realizar_cierre"
P_FACTURAR = "operacion.capturar_factura"
P_CONCENTRADO = "operacion.ver_concentrado"
P_HONORARIOS = "operacion.gestionar_honorarios"
P_VER_PACIENTES = "pacientes.view_paciente"
P_EDITAR_PACIENTE = "pacientes.change_paciente"
P_FUSIONAR = "pacientes.fusionar_pacientes"
P_BITACORA = "cuentas.view_bitacora"

_CATALOGOS_LECTURA = [
    "catalogos.view_especialidad",
    "catalogos.view_medico",
    "catalogos.view_estudio",
    "catalogos.view_empresa",
    "catalogos.view_recomendacion",
]

PERMISOS_POR_ROL: dict[str, list[str]] = {
    # Registra pacientes y servicios. No maneja dinero.
    RECEPCION: [
        P_REGISTRAR,
        P_VER_PACIENTES,
        "pacientes.add_paciente",
        P_EDITAR_PACIENTE,
        *_CATALOGOS_LECTURA,
    ],
    # Cobra, imprime el pase y ve su corte preliminar. No cierra ni factura.
    CAJA: [
        P_COBRAR,
        P_VER_PACIENTES,
        *_CATALOGOS_LECTURA,
    ],
    # Una sola persona: caja + cierre del día + facturas + cancelaciones.
    CIERRE: [
        P_COBRAR,
        P_CANCELAR,
        P_CIERRE,
        P_FACTURAR,
        P_CONCENTRADO,
        P_HONORARIOS,
        P_VER_PACIENTES,
        P_EDITAR_PACIENTE,
        *_CATALOGOS_LECTURA,
    ],
    # Cuentas: concentrado, pagos a médicos y consulta de facturas.
    CONTABILIDAD: [
        P_CONCENTRADO,
        P_HONORARIOS,
        P_VER_PACIENTES,
        *_CATALOGOS_LECTURA,
    ],
    # Administra catálogos, usuarios, duplicados y bitácora.
    ADMINISTRACION: [
        P_REGISTRAR,
        P_COBRAR,
        P_CANCELAR,
        P_CIERRE,
        P_FACTURAR,
        P_CONCENTRADO,
        P_HONORARIOS,
        P_VER_PACIENTES,
        "pacientes.add_paciente",
        P_EDITAR_PACIENTE,
        P_FUSIONAR,
        P_BITACORA,
        "catalogos.add_especialidad",
        "catalogos.change_especialidad",
        "catalogos.view_especialidad",
        "catalogos.add_medico",
        "catalogos.change_medico",
        "catalogos.view_medico",
        "catalogos.add_estudio",
        "catalogos.change_estudio",
        "catalogos.view_estudio",
        "catalogos.add_empresa",
        "catalogos.change_empresa",
        "catalogos.view_empresa",
        "catalogos.add_recomendacion",
        "catalogos.change_recomendacion",
        "catalogos.view_recomendacion",
        "catalogos.change_configuracionhospital",
        "catalogos.view_configuracionhospital",
        "catalogos.view_contador",
        "catalogos.change_contador",
        "auth.add_user",
        "auth.change_user",
        "auth.view_user",
        "auth.view_group",
    ],
}


def sincronizar_roles(**kwargs):
    """Crea los grupos y les asigna exactamente los permisos definidos arriba."""
    from django.contrib.auth.models import Group, Permission

    for nombre, permisos in PERMISOS_POR_ROL.items():
        grupo, _ = Group.objects.get_or_create(name=nombre)
        objetos = []
        for permiso in permisos:
            app_label, codename = permiso.split(".", 1)
            try:
                objetos.append(
                    Permission.objects.get(content_type__app_label=app_label, codename=codename)
                )
            except Permission.DoesNotExist:
                continue
        grupo.permissions.set(objetos)
