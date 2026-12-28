import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from catalogos.models import Empresa, Especialidad, Medico
from cuentas import roles
from cuentas.models import clave_de, registrar

from .. import concentrado as conc
from .. import servicios
from ..models import CERO, Pago, Pase, redondear


def _opciones_filtros():
    User = get_user_model()
    return {
        "especialidades": Especialidad.objects.all(),
        "medicos": Medico.objects.filter(es_proveedor_externo=False),
        "empresas": Empresa.objects.all(),
        "usuarios": User.objects.filter(is_active=True).select_related("perfil").order_by("username"),
        "estados": Pase.ESTADOS,
        "honorarios": Pase.HONORARIO_ESTADOS,
        "metodos": Pago.METODOS,
    }


@permission_required(roles.P_CONCENTRADO, raise_exception=True)
def concentrado(request):
    filtros = conc.filtros_desde(request.GET)
    qs = conc.consulta(filtros)
    pagina = Paginator(qs, 100).get_page(request.GET.get("pagina"))
    for pase in pagina:
        montos = pase.montos_por_metodo()
        pase.efectivo = montos[Pago.EFECTIVO]
        pase.tarjeta = montos[Pago.DEBITO] + montos[Pago.CREDITO]
        pase.transferencia = montos[Pago.TRANSFERENCIA]
        pase.aseguradora = montos[Pago.ASEGURADORA]
    consulta_sin_pagina = request.GET.copy()
    consulta_sin_pagina.pop("pagina", None)
    return render(request, "operacion/concentrado.html", {
        "filtros": filtros,
        "pagina": pagina,
        "totales": conc.totales(qs),
        "consulta": consulta_sin_pagina.urlencode(),
        **_opciones_filtros(),
    })


@permission_required(roles.P_CONCENTRADO, raise_exception=True)
def concentrado_excel(request):
    filtros = conc.filtros_desde(request.GET)
    qs = conc.consulta(filtros)
    contenido = conc.libro_excel(qs, filtros, clave_de(request.user))
    registrar(request, "EXPORTACION",
              f"Exportó el concentrado del {filtros['desde']:%d/%m/%Y} al {filtros['hasta']:%d/%m/%Y}.")
    nombre = f"concentrado_{filtros['desde']:%Y%m%d}_{filtros['hasta']:%Y%m%d}.xlsx"
    respuesta = HttpResponse(
        contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


@permission_required(roles.P_HONORARIOS, raise_exception=True)
def honorarios(request):
    if request.method == "POST":
        try:
            fecha = datetime.date.fromisoformat(request.POST.get("fecha_pago", ""))
        except ValueError:
            fecha = None
        try:
            ids = [int(i) for i in request.POST.getlist("pases")]
            n = servicios.pagar_honorarios(
                pase_ids=ids, usuario=request.user, fecha_pago=fecha,
                semana=request.POST.get("semana", ""), forma=request.POST.get("forma", ""),
                referencia=request.POST.get("referencia", ""), recibo=request.POST.get("recibo", ""),
                actor=request,
            )
        except (servicios.ErrorOperacion, ValueError) as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Se registró el pago de {n} honorario(s). Ya aparecen en verde.")
        return redirect(f"{reverse('operacion:honorarios')}?{request.POST.get('consulta', '')}")

    desde_def, hasta_def = conc.quincena_actual()
    filtros = conc.filtros_desde(request.GET)
    estado = request.GET.get("estado", Pase.H_POR_PAGAR)
    if estado not in dict(Pase.HONORARIO_ESTADOS):
        estado = Pase.H_POR_PAGAR
    qs = (
        Pase.objects.filter(
            registro__fecha__range=(filtros["desde"], filtros["hasta"]), honorario_estado=estado,
        )
        .exclude(estado__in=[Pase.CANCELADO, Pase.PENDIENTE])
        .select_related("registro__paciente", "especialidad", "medico", "honorario_pagado_por")
        .order_by("medico__clave", "registro__fecha", "folio")
    )
    if filtros["medico"]:
        qs = qs.filter(medico_id=filtros["medico"])
    if filtros["especialidad"]:
        qs = qs.filter(especialidad_id=filtros["especialidad"])
    por_medico = list(
        qs.values("medico__clave", "medico__nombre").annotate(total=Sum("honorario")).order_by("medico__clave")
    )
    return render(request, "operacion/honorarios.html", {
        "filtros": filtros,
        "estado": estado,
        "pases": qs[:500],
        "total": redondear(qs.aggregate(t=Sum("honorario"))["t"] or CERO),
        "por_medico": por_medico,
        "hoy": timezone.localdate(),
        "formas": Pase.FORMAS_PAGO_MEDICO,
        "consulta": request.GET.urlencode(),
        "estados_honorario": [
            (Pase.H_POR_PAGAR, "Por pagar al médico"),
            (Pase.H_PAGADO, "Ya pagados"),
            (Pase.H_DIRECTO, "Pagó directo al médico"),
        ],
        **_opciones_filtros(),
    })
