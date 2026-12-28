import json

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from catalogos.models import Empresa, Especialidad, Estudio, Medico, Recomendacion, fecha_operativa
from cuentas import roles
from cuentas.models import clave_de, registrar
from pacientes.busqueda import posibles_duplicados
from pacientes.forms import PacienteForm
from pacientes.models import Paciente

from .. import servicios
from . import volver
from ..models import Pase, Registro


def catalogo_para_pantalla() -> dict:
    """Catálogo que usa la pantalla de recepción (precios siempre del servidor)."""
    especialidades = list(Especialidad.objects.filter(activo=True).values("id", "nombre"))
    medicos = []
    for m in Medico.objects.filter(activo=True, es_proveedor_externo=False).prefetch_related("especialidades"):
        medicos.append({
            "id": m.id, "clave": m.clave, "nombre": m.nombre,
            "especialidades": [e.id for e in m.especialidades.all()],
        })
    estudios = [
        {
            "id": e.id, "nombre": e.nombre, "clave": e.clave, "especialidad_id": e.especialidad_id,
            "precio": str(e.precio), "preparacion": e.preparacion, "tiempo_entrega": e.tiempo_entrega,
            "medico_sugerido_id": e.medico_sugerido_id,
        }
        for e in Estudio.objects.filter(activo=True, especialidad__activo=True)
    ]
    return {
        "especialidades": especialidades,
        "medicos": medicos,
        "estudios": estudios,
        "empresas": list(Empresa.objects.filter(activo=True).values("id", "nombre", "tipo")),
        "recomendaciones": list(Recomendacion.objects.filter(activo=True).values("id", "nombre")),
        "particular_id": Empresa.particular().id,
    }


def registro_resumen(registro: Registro, usuario=None) -> dict:
    pases = [p for p in registro.pases.all() if p.estado != Pase.CANCELADO]
    return {
        "id": registro.id,
        "numero": registro.numero,
        "paciente": registro.paciente.nombre_completo,
        "paciente_id": registro.paciente_id,
        "hora": timezone.localtime(registro.creado).strftime("%H:%M"),
        "estado": registro.estado,
        "estado_texto": registro.get_estado_display(),
        "recepcionista": clave_de(registro.recepcionista),
        "mio": usuario is not None and registro.recepcionista_id == usuario.id,
        "servicios": [f"{p.especialidad.nombre}: {p.concepto}" for p in pases],
        "url": f"/registro/{registro.id}/",
    }


@permission_required(roles.P_REGISTRAR, raise_exception=True)
def recepcion(request):
    hoy = (
        Registro.objects.filter(fecha=fecha_operativa())
        .select_related("paciente", "recepcionista")
        .prefetch_related("pases__especialidad")
        .order_by("-creado")[:60]
    )
    paciente_inicial = None
    pedido = request.GET.get("paciente", "")
    if pedido.isdigit():
        paciente = Paciente.objects.select_related("empresa").filter(pk=int(pedido)).first()
        while paciente and not paciente.activo and paciente.fusionado_en_id:
            paciente = paciente.fusionado_en
        if paciente and paciente.activo:
            paciente_inicial = paciente.como_dict()
    return render(request, "operacion/recepcion.html", {
        "catalogo": catalogo_para_pantalla(),
        "registros_hoy": [registro_resumen(r, request.user) for r in hoy],
        "form_paciente": PacienteForm(initial={"titular": "MISMO"}),
        "paciente_inicial": paciente_inicial,
    })


@require_GET
@permission_required(roles.P_REGISTRAR, raise_exception=True)
def api_hoy(request):
    hoy = (
        Registro.objects.filter(fecha=fecha_operativa())
        .select_related("paciente", "recepcionista")
        .prefetch_related("pases__especialidad")
        .order_by("-creado")[:60]
    )
    return JsonResponse({"registros": [registro_resumen(r, request.user) for r in hoy]})


def _error(mensaje, status=400, **extra):
    return JsonResponse({"ok": False, "mensaje": mensaje, **extra}, status=status)


@require_POST
@permission_required(roles.P_REGISTRAR, raise_exception=True)
def api_registrar(request):
    """Recibe el formulario de recepción (JSON) y crea el registro que verá caja."""
    try:
        datos = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("No se pudieron leer los datos. Recarga la página.")
    if not isinstance(datos, dict):
        return _error("Datos inválidos.")

    servicios_datos = datos.get("servicios")
    if not isinstance(servicios_datos, list) or not all(isinstance(s, dict) for s in servicios_datos):
        return _error("Agrega al menos un servicio antes de enviar a caja.")

    paciente = None
    form = None
    if datos.get("paciente_id"):
        paciente = Paciente.objects.filter(pk=datos.get("paciente_id"), activo=True).first()
        if paciente is None:
            return _error("No encontramos a ese paciente. Búscalo de nuevo.")
        if not paciente.acepta_aviso_privacidad and not datos.get("acepta_aviso"):
            return _error("El paciente debe aceptar el aviso de privacidad.", campo="acepta_aviso")
    else:
        datos_paciente = datos.get("paciente") if isinstance(datos.get("paciente"), dict) else {}
        datos_paciente = {**datos_paciente, "acepta_aviso_privacidad": bool(datos.get("acepta_aviso"))}
        form = PacienteForm(data=datos_paciente)
        if not form.is_valid():
            errores = {campo: [e["message"] for e in lista] for campo, lista in form.errors.get_json_data().items()}
            return _error("Revisa los datos del paciente marcados en rojo.", errores=errores)
        limpio = form.cleaned_data
        similares = posibles_duplicados(
            nombre=limpio["nombre"], apellido_paterno=limpio["apellido_paterno"],
            apellido_materno=limpio.get("apellido_materno", ""),
            fecha_nacimiento=limpio.get("fecha_nacimiento"), telefono=limpio.get("telefono", ""),
            curp=limpio.get("curp", ""),
        )
        if any(s["nivel"] == "alto" for s in similares) and not datos.get("confirmar_nuevo"):
            return _error(
                "Este paciente parece estar ya en el directorio. Elige al paciente correcto o confirma que es otra persona.",
                status=409, similares=similares,
            )

    empresa = Empresa.objects.filter(pk=datos.get("empresa_id") or 0, activo=True).first()
    recomendacion = Recomendacion.objects.filter(pk=datos.get("recomendacion_id") or 0, activo=True).first()

    try:
        with transaction.atomic():
            if paciente is None:
                paciente = form.save(commit=False)
                paciente.creado_por = request.user
                if empresa and not paciente.empresa_id:
                    paciente.empresa = empresa
                if recomendacion and not paciente.recomendacion_id:
                    paciente.recomendacion = recomendacion
                paciente.save()
                registrar(request, "PACIENTE_NUEVO", f"Dio de alta al paciente {paciente}.", paciente)
            elif datos.get("acepta_aviso") and not paciente.acepta_aviso_privacidad:
                paciente.acepta_aviso_privacidad = True
                paciente.save()
            registro = servicios.crear_registro(
                recepcionista=request.user,
                paciente=paciente,
                servicios=servicios_datos,
                empresa=empresa,
                titular=str(datos.get("titular") or ""),
                recomendacion=recomendacion,
                observaciones=str(datos.get("observaciones") or ""),
                actor=request,
            )
    except servicios.ErrorOperacion as error:
        return _error(str(error))
    except (TypeError, ValueError):
        return _error("Algún dato del servicio no es válido. Recarga la página e inténtalo de nuevo.")

    return JsonResponse({
        "ok": True,
        "registro": {
            "id": registro.id,
            "numero": registro.numero,
            "paciente": paciente.nombre_completo,
            "paciente_id": paciente.id,
            "total": str(registro.total),
            "servicios": [f"{p.especialidad.nombre}: {p.concepto}" for p in registro.pases.all()],
        },
    })


@permission_required(roles.P_VER_PACIENTES, raise_exception=True)
def registro_detalle(request, pk):
    registro = get_object_or_404(
        Registro.objects.select_related("paciente", "empresa", "recepcionista__perfil", "recomendacion", "cancelado_por"),
        pk=pk,
    )
    pases = list(
        registro.pases.select_related("especialidad", "medico", "cajero__perfil", "factura", "registro")
        .prefetch_related("conceptos", "pagos__cajero__perfil", "pagos__corte")
    )
    for pase in pases:
        pase.impedimento = servicios.impedimento_para_cancelar(request.user, pase)
    vigentes = [p for p in pases if p.estado != Pase.CANCELADO]
    return render(request, "operacion/registro_detalle.html", {
        "registro": registro,
        "pases": pases,
        "pagos": sorted((pago for p in pases for pago in p.pagos.all()), key=lambda pago: pago.creado),
        "puede_cancelar_todo": bool(vigentes) and not any(p.impedimento for p in vigentes),
        "en_cola": registro.estado in (Registro.PENDIENTE, Registro.PARCIAL),
        "con_folio": any(p.folio for p in vigentes),
    })


@require_POST
def cancelar_registro(request, pk):
    registro = get_object_or_404(Registro, pk=pk)
    try:
        servicios.cancelar_registro(
            registro_id=registro.pk, usuario=request.user, motivo=request.POST.get("motivo", ""), actor=request,
        )
    except servicios.ErrorOperacion as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{registro.numero} quedó cancelado.")
    return volver(request, "operacion:registro_detalle", pk=registro.pk)
