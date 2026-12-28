from django.urls import reverse

from . import roles
from .models import clave_de


def usuario_actual(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    from catalogos.models import ConfiguracionHospital, turno_actual

    def puede(*permisos):
        return any(user.has_perm(p) for p in permisos)

    menu = []

    def agregar(nombre, url_name, *permisos, prefijo=None):
        if permisos and not puede(*permisos):
            return
        url = reverse(url_name)
        activo = request.path.startswith(prefijo or url)
        menu.append({"nombre": nombre, "url": url, "activo": activo})

    agregar("Recepción", "operacion:recepcion", roles.P_REGISTRAR)
    agregar("Caja", "operacion:caja", roles.P_COBRAR)
    agregar("Corte de caja", "operacion:corte", roles.P_COBRAR, roles.P_CIERRE)
    agregar("Pacientes", "pacientes:lista", roles.P_VER_PACIENTES)
    agregar("Concentrado", "operacion:concentrado", roles.P_CONCENTRADO)
    agregar("Honorarios", "operacion:honorarios", roles.P_HONORARIOS)
    agregar("Facturas", "operacion:facturas", roles.P_FACTURAR, roles.P_CONCENTRADO)
    agregar("Bitácora", "cuentas:bitacora", roles.P_BITACORA)

    return {
        "menu_principal": menu,
        "turno_actual": turno_actual(),
        "clave_usuario": clave_de(user),
        "hospital": ConfiguracionHospital.obtener(),
        "es_admin": user.is_staff,
        "permisos": {
            "registrar": puede(roles.P_REGISTRAR),
            "cobrar": puede(roles.P_COBRAR),
            "cancelar": puede(roles.P_CANCELAR),
            "cierre": puede(roles.P_CIERRE),
            "facturar": puede(roles.P_FACTURAR),
            "concentrado": puede(roles.P_CONCENTRADO),
            "honorarios": puede(roles.P_HONORARIOS),
            "editar_paciente": puede(roles.P_EDITAR_PACIENTE),
            "fusionar": puede(roles.P_FUSIONAR),
        },
    }
