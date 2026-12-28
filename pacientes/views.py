from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.db.models import Count, Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from cuentas import roles
from cuentas.models import registrar

from . import busqueda
from .forms import PacienteForm
from .models import Paciente, fecha_desde_texto


@permission_required(roles.P_VER_PACIENTES, raise_exception=True)
def lista(request):
    q = request.GET.get("q", "").strip()
    if q:
        resultados = busqueda.buscar(q, limite=60)
    else:
        resultados = list(
            Paciente.objects.filter(activo=True).select_related("empresa").order_by("-creado")[:30]
        )
    ultimas = dict(
        Paciente.objects.filter(pk__in=[p.pk for p in resultados])
        .annotate(u=Max("registros__creado")).values_list("pk", "u")
    )
    for p in resultados:
        p.ultima_visita = ultimas.get(p.pk)
    return render(request, "pacientes/lista.html", {
        "q": q,
        "resultados": resultados,
        "total_directorio": Paciente.objects.filter(activo=True).count(),
    })


@permission_required(roles.P_VER_PACIENTES, raise_exception=True)
def detalle(request, pk):
    paciente = get_object_or_404(Paciente.objects.select_related("empresa", "recomendacion", "fusionado_en"), pk=pk)
    if not paciente.activo and paciente.fusionado_en_id:
        messages.info(request, f"El ID {paciente.pk} se fusionó con el ID {paciente.fusionado_en_id}.")
        return redirect(paciente.fusionado_en)
    registros = (
        paciente.registros.select_related("recepcionista", "empresa")
        .prefetch_related("pases__especialidad", "pases__medico")
        .order_by("-creado")
    )
    pagina = Paginator(registros, 15).get_page(request.GET.get("pagina"))
    similares = []
    if request.user.has_perm(roles.P_FUSIONAR):
        similares = busqueda.posibles_duplicados(
            nombre=paciente.nombre, apellido_paterno=paciente.apellido_paterno,
            apellido_materno=paciente.apellido_materno, fecha_nacimiento=paciente.fecha_nacimiento,
            telefono=paciente.telefono, curp=paciente.curp, excluir_id=paciente.pk,
        )
    return render(request, "pacientes/detalle.html", {
        "paciente": paciente, "pagina": pagina, "similares": similares,
    })


@permission_required("pacientes.add_paciente", raise_exception=True)
def nuevo(request):
    form = PacienteForm(request.POST or None, initial={"titular": "MISMO"})
    similares = []
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        similares = busqueda.posibles_duplicados(
            nombre=datos["nombre"], apellido_paterno=datos["apellido_paterno"],
            apellido_materno=datos.get("apellido_materno", ""),
            fecha_nacimiento=datos.get("fecha_nacimiento"), telefono=datos.get("telefono", ""),
            curp=datos.get("curp", ""),
        )
        altos = [s for s in similares if s["nivel"] == "alto"]
        if altos and request.POST.get("confirmar_nuevo") != "1":
            messages.warning(
                request,
                "Encontramos pacientes que podrían ser la misma persona. Revisa la lista antes de guardar.",
            )
        else:
            paciente = form.save(commit=False)
            paciente.creado_por = request.user
            paciente.save()
            registrar(request, "PACIENTE_NUEVO", f"Dio de alta al paciente {paciente}.", paciente)
            messages.success(request, f"Paciente guardado con el ID {paciente.pk}.")
            return redirect(paciente)
    return render(request, "pacientes/form.html", {
        "form": form, "similares": similares, "titulo": "Nuevo paciente",
    })


@permission_required(roles.P_EDITAR_PACIENTE, raise_exception=True)
def editar(request, pk):
    paciente = get_object_or_404(Paciente, pk=pk, activo=True)
    antes = paciente.nombre_completo
    form = PacienteForm(request.POST or None, instance=paciente)
    if request.method == "POST" and form.is_valid():
        paciente = form.save()
        cambios = ", ".join(form.changed_data) or "sin cambios"
        registrar(request, "PACIENTE_EDITADO", f"Editó al paciente {paciente.pk} ({antes}): {cambios}.", paciente)
        messages.success(request, "Datos del paciente actualizados.")
        return redirect(paciente)
    return render(request, "pacientes/form.html", {
        "form": form, "paciente": paciente, "titulo": f"Editar paciente {paciente.pk}",
    })


@require_POST
@permission_required(roles.P_FUSIONAR, raise_exception=True)
def fusionar(request, pk):
    principal = get_object_or_404(Paciente, pk=pk, activo=True)
    duplicado_id = busqueda.solo_numero_id(request.POST.get("duplicado_id", ""))
    duplicado = Paciente.objects.filter(pk=duplicado_id).first() if duplicado_id else None
    if duplicado is None:
        messages.error(request, "Escribe el ID del paciente duplicado.")
        return redirect(principal)
    try:
        movidos = busqueda.fusionar(principal, duplicado, request)
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"El ID {duplicado.pk} quedó fusionado en el ID {principal.pk}. Se movieron {movidos} visita(s).",
        )
    return redirect(principal)


@permission_required(roles.P_FUSIONAR, raise_exception=True)
def duplicados(request):
    grupos = busqueda.grupos_duplicados()
    conteo = dict(
        Paciente.objects.filter(pk__in=[p.pk for g in grupos for p in g])
        .annotate(n=Count("registros")).values_list("pk", "n")
    )
    for grupo in grupos:
        for p in grupo:
            p.visitas = conteo.get(p.pk, 0)
    return render(request, "pacientes/duplicados.html", {"grupos": grupos})


@require_GET
@permission_required(roles.P_VER_PACIENTES, raise_exception=True)
def api_buscar(request):
    resultados = busqueda.buscar(request.GET.get("q", ""), limite=12)
    return JsonResponse({"resultados": [p.como_dict() for p in resultados]})


@require_GET
@permission_required(roles.P_VER_PACIENTES, raise_exception=True)
def api_similares(request):
    g = request.GET
    if len(g.get("apellido_paterno", "").strip()) < 2 or len(g.get("nombre", "").strip()) < 2:
        return JsonResponse({"similares": []})
    similares = busqueda.posibles_duplicados(
        nombre=g.get("nombre", ""), apellido_paterno=g.get("apellido_paterno", ""),
        apellido_materno=g.get("apellido_materno", ""),
        fecha_nacimiento=fecha_desde_texto(g.get("fecha_nacimiento", "")),
        telefono=g.get("telefono", ""), curp=g.get("curp", ""),
    )
    return JsonResponse({"similares": similares})
