import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from catalogos.models import fecha_operativa, turno_actual
from cuentas import roles

from .. import servicios
from ..models import CorteCaja, Pago


def _puede_ver(user):
    return user.has_perm(roles.P_COBRAR) or user.has_perm(roles.P_CIERRE)


def _fecha_turno(datos):
    try:
        fecha = datetime.date.fromisoformat(datos.get("fecha", ""))
    except ValueError:
        fecha = fecha_operativa()
    try:
        turno = int(datos.get("turno", ""))
    except ValueError:
        turno = turno_actual()
    return fecha, turno if turno in (1, 2, 3) else turno_actual()


def corte(request):
    if not _puede_ver(request.user):
        raise PermissionDenied
    fecha, turno = _fecha_turno(request.GET)
    resumen = servicios.resumen_corte(fecha, turno)
    pendientes_otros = (
        Pago.objects.filter(corte__isnull=True, cancelado=False)
        .exclude(fecha=fecha, turno=turno)
        .values("fecha", "turno").distinct().order_by("fecha", "turno")[:10]
    )
    return render(request, "operacion/corte.html", {
        "resumen": resumen,
        "fecha": fecha,
        "turno": turno,
        "metodos": Pago.METODOS,
        "puede_cerrar": request.user.has_perm(roles.P_CIERRE),
        "cortes": CorteCaja.objects.select_related("realizado_por")[:15],
        "pendientes_otros": pendientes_otros,
    })


@require_POST
def cerrar(request):
    if not request.user.has_perm(roles.P_CIERRE):
        raise PermissionDenied
    fecha, turno = _fecha_turno(request.POST)
    try:
        corte = servicios.cerrar_corte(
            fecha=fecha, turno=turno, usuario=request.user,
            fondo_inicial=request.POST.get("fondo_inicial", "0"),
            efectivo_contado=request.POST.get("efectivo_contado", "0"),
            observaciones=request.POST.get("observaciones", ""),
            actor=request,
        )
    except servicios.ErrorOperacion as error:
        messages.error(request, str(error))
        return redirect(f"{reverse('operacion:corte')}?fecha={fecha.isoformat()}&turno={turno}")
    messages.success(request, "Corte cerrado. Los cobros de este turno ya no se pueden modificar.")
    return redirect("operacion:corte_detalle", pk=corte.pk)


def detalle(request, pk):
    if not _puede_ver(request.user):
        raise PermissionDenied
    corte = get_object_or_404(CorteCaja.objects.select_related("realizado_por"), pk=pk)
    pagos = corte.pagos.select_related("pase__registro__paciente", "pase__especialidad", "cajero").order_by("creado")
    return render(request, "operacion/corte_detalle.html", {
        "corte": corte, "pagos": pagos, "salidas": corte.salidas.select_related("usuario"),
    })
