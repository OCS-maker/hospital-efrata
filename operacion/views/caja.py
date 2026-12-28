import json

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from catalogos.models import ConfiguracionHospital, fecha_operativa
from cuentas import roles
from cuentas.models import clave_de

from .. import servicios
from ..models import CERO, Pago, Pase, Registro
from . import volver


def _cola():
    return (
        Registro.objects.filter(estado__in=[Registro.PENDIENTE, Registro.PARCIAL])
        .select_related("paciente", "empresa", "recepcionista")
        .prefetch_related("pases__especialidad")
        .order_by("creado")
    )


def _fila_cola(registro: Registro) -> dict:
    ahora = timezone.now()
    pases = [p for p in registro.pases.all() if p.estado != Pase.CANCELADO]
    total = sum((p.total for p in pases), CERO)
    pagado = sum((p.pagado for p in pases), CERO)
    return {
        "id": registro.id,
        "numero": registro.numero,
        "paciente": registro.paciente.nombre_completo,
        "paciente_id": registro.paciente_id,
        "edad": registro.paciente.edad_texto,
        "empresa": registro.empresa.nombre,
        "hora": timezone.localtime(registro.creado).strftime("%H:%M"),
        "espera_min": int((ahora - registro.creado).total_seconds() // 60),
        "de_otro_dia": registro.fecha != fecha_operativa(),
        "recepcionista": clave_de(registro.recepcionista),
        "servicios": [{"area": p.especialidad.nombre, "concepto": p.concepto} for p in pases],
        "total": f"{total:,.2f}",
        "saldo": f"{total - pagado:,.2f}",
        "estado": registro.estado,
        "estado_texto": registro.get_estado_display(),
        "observaciones": registro.observaciones,
    }


@permission_required(roles.P_COBRAR, raise_exception=True)
def caja(request):
    hoy = fecha_operativa()
    cobrados = (
        Pase.objects.filter(fecha_cobro=hoy, folio__isnull=False)
        .select_related("registro__paciente", "especialidad", "cajero__perfil")
        .order_by("-cobrado_en")[:80]
    )
    return render(request, "operacion/caja.html", {
        "cola": {"cola": [_fila_cola(r) for r in _cola()]},
        "cobrados": cobrados,
        "seleccionado": request.GET.get("registro", ""),
    })


@require_GET
@permission_required(roles.P_COBRAR, raise_exception=True)
def api_cola(request):
    return JsonResponse({"cola": [_fila_cola(r) for r in _cola()], "hora": timezone.localtime().strftime("%H:%M:%S")})


@permission_required(roles.P_COBRAR, raise_exception=True)
def detalle(request, pk):
    registro = get_object_or_404(
        Registro.objects.select_related("paciente", "empresa", "recepcionista"), pk=pk,
    )
    pases = list(
        registro.pases.exclude(estado=Pase.CANCELADO)
        .select_related("especialidad", "medico").prefetch_related("conceptos", "pagos")
    )
    config = ConfiguracionHospital.obtener()
    contexto = {
        "registro": registro,
        "pases": pases,
        "por_cobrar": [p for p in pases if p.estado in (Pase.PENDIENTE, Pase.PARCIAL)],
        "metodos": Pago.METODOS,
        "descuento_maximo": config.descuento_maximo_caja,
        "puede_autorizar": request.user.has_perm(roles.P_CANCELAR) or request.user.has_perm(roles.P_CIERRE),
        "lineas_pago": range(3),
    }
    if request.headers.get("X-Fragmento") != "1":
        return redirect(f"{reverse('operacion:caja')}?registro={registro.pk}")
    return render(request, "operacion/caja_detalle.html", contexto)


def _lineas_desde_post(post) -> list[servicios.LineaCobro]:
    lineas = []
    for valor in post.getlist("pases"):
        try:
            pase_id = int(valor)
        except ValueError:
            raise servicios.ErrorOperacion("Servicio no válido.") from None
        pagos = []
        for n in range(5):
            monto = post.get(f"monto_{pase_id}_{n}", "").strip()
            if not monto:
                continue
            pagos.append((
                post.get(f"metodo_{pase_id}_{n}", Pago.EFECTIVO),
                servicios.a_decimal(monto),
                post.get(f"ref_{pase_id}_{n}", ""),
            ))
        honorario = post.get(f"honorario_{pase_id}", "").strip()
        lineas.append(servicios.LineaCobro(
            pase_id=pase_id,
            descuento_pct=servicios.a_decimal(post.get(f"descuento_{pase_id}", "0") or "0", "descuento"),
            motivo_descuento=post.get(f"motivo_{pase_id}", ""),
            paga_directo_medico=post.get(f"directo_{pase_id}") == "1",
            honorario=servicios.a_decimal(honorario, "honorario") if honorario else None,
            autorizacion=post.get(f"autorizacion_{pase_id}", ""),
            anticipo=post.get(f"anticipo_{pase_id}") == "1",
            pagos=pagos,
        ))
    return lineas


@require_POST
@permission_required(roles.P_COBRAR, raise_exception=True)
def cobrar(request, pk):
    try:
        lineas = _lineas_desde_post(request.POST)
        cobrados = servicios.cobrar(registro_id=pk, cajero=request.user, lineas=lineas, actor=request)
    except servicios.ErrorOperacion as error:
        messages.error(request, str(error))
        return redirect(f"{reverse('operacion:caja')}?registro={pk}")
    folios = ", ".join(str(p.folio) for p in cobrados)
    messages.success(request, f"Cobro registrado. Folio(s): {folios}.")
    return redirect(f"{reverse('operacion:imprimir_registro', args=[pk])}?imprimir=1")


@permission_required(roles.P_COBRAR, raise_exception=True)
def imprimir_registro(request, pk):
    registro = get_object_or_404(
        Registro.objects.select_related("paciente", "empresa", "recomendacion", "recepcionista__perfil"), pk=pk,
    )
    pases = list(
        registro.pases.filter(folio__isnull=False).exclude(estado=Pase.CANCELADO)
        .select_related("especialidad", "medico", "cajero__perfil").prefetch_related("conceptos", "pagos")
        .order_by("folio")
    )
    solo = request.GET.get("folio")
    if solo:
        pases = [p for p in pases if str(p.folio) == solo]
    for pase in pases:
        montos = pase.montos_por_metodo()
        pase.marcas = {
            "efectivo": montos[Pago.EFECTIVO] > 0,
            "transferencia": montos[Pago.TRANSFERENCIA] > 0,
            "debito": montos[Pago.DEBITO] > 0,
            "credito": montos[Pago.CREDITO] > 0,
            "aseguradora": montos[Pago.ASEGURADORA] > 0,
            "directo": pase.paga_directo_medico,
        }
    return render(request, "operacion/pase_imprimir.html", {
        "registro": registro,
        "pases": pases,
        "auto_imprimir": request.GET.get("imprimir") == "1",
        "clave_recepcion": clave_de(registro.recepcionista),
    })


@require_POST
@permission_required(roles.P_COBRAR, raise_exception=True)
def api_impresion(request):
    try:
        ids = [int(i) for i in json.loads(request.body or b"{}").get("pases", [])]
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return JsonResponse({"ok": False}, status=400)
    pases = list(Pase.objects.filter(pk__in=ids, folio__isnull=False))
    servicios.registrar_impresion(pases=pases, usuario=request.user, actor=request)
    return JsonResponse({"ok": True})


@require_POST
def cancelar_pase(request, pk):
    pase = get_object_or_404(Pase.objects.select_related("registro"), pk=pk)
    try:
        servicios.cancelar_pase(pase_id=pk, usuario=request.user, motivo=request.POST.get("motivo", ""), actor=request)
    except servicios.ErrorOperacion as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Se canceló «{pase.concepto}».")
    return volver(request, "operacion:registro_detalle", pk=pase.registro_id)
