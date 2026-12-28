import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from cuentas import roles
from pacientes.fonetica import normalizar

from .. import servicios
from ..models import Factura, Pase


def _puede_ver(user):
    return user.has_perm(roles.P_FACTURAR) or user.has_perm(roles.P_CONCENTRADO)


def facturas(request):
    if not _puede_ver(request.user):
        raise PermissionDenied
    puede_capturar = request.user.has_perm(roles.P_FACTURAR)

    if request.method == "POST":
        if not puede_capturar:
            raise PermissionDenied
        try:
            ids = [int(i) for i in request.POST.getlist("pases")]
            fecha = request.POST.get("fecha", "")
            factura = servicios.capturar_factura(
                pase_ids=ids, usuario=request.user, actor=request,
                datos={
                    **{k: request.POST.get(k, "") for k in (
                        "rfc", "razon_social", "regimen_fiscal", "uso_cfdi", "codigo_postal",
                        "email", "serie", "numero", "notas")},
                    "fecha": datetime.date.fromisoformat(fecha) if fecha else None,
                },
            )
        except (servicios.ErrorOperacion, ValueError) as error:
            messages.error(request, str(error))
            return redirect(f"{reverse('operacion:facturas')}?{request.POST.get('consulta', '')}")
        messages.success(request, f"Factura capturada: {factura}.")
        return redirect("operacion:facturas")

    q = request.GET.get("q", "").strip()
    por_facturar = (
        Pase.objects.filter(factura__isnull=True, folio__isnull=False, estado__in=[Pase.PAGADO, Pase.PARCIAL])
        .select_related("registro__paciente", "especialidad").order_by("-folio")
    )
    if q:
        if q.isdigit():
            por_facturar = por_facturar.filter(Q(folio=int(q)) | Q(registro__paciente_id=int(q)))
        else:
            for palabra in normalizar(q).split():
                por_facturar = por_facturar.filter(registro__paciente__nombre_normalizado__contains=palabra)
    estado = request.GET.get("estado", "")
    capturadas = Factura.objects.select_related("capturada_por").prefetch_related("pases")
    if estado in dict(Factura.ESTADOS):
        capturadas = capturadas.filter(estado=estado)
    return render(request, "operacion/facturas.html", {
        "q": q,
        "estado": estado,
        "por_facturar": por_facturar[:60] if q else por_facturar[:25],
        "capturadas": Paginator(capturadas, 25).get_page(request.GET.get("pagina")),
        "puede_capturar": puede_capturar,
        "regimenes": Factura.REGIMENES,
        "usos": Factura.USOS_CFDI,
        "estados": Factura.ESTADOS,
        "consulta": request.GET.urlencode(),
    })


@require_POST
def emitir(request, pk):
    get_object_or_404(Factura, pk=pk)
    try:
        fecha = request.POST.get("fecha", "")
        servicios.emitir_factura(
            factura_id=pk, usuario=request.user, serie=request.POST.get("serie", "B"),
            numero=request.POST.get("numero", ""),
            fecha=datetime.date.fromisoformat(fecha) if fecha else None, actor=request,
        )
    except (servicios.ErrorOperacion, ValueError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Se registró el número de factura.")
    return redirect("operacion:facturas")


@require_POST
def cancelar(request, pk):
    get_object_or_404(Factura, pk=pk)
    try:
        servicios.cancelar_factura(factura_id=pk, usuario=request.user,
                                   motivo=request.POST.get("motivo", ""), actor=request)
    except servicios.ErrorOperacion as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Factura cancelada; sus pases vuelven a «por facturar».")
    return redirect("operacion:facturas")
