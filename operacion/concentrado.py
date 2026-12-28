"""
Concentrado (base maestra): filtros compartidos por la pantalla y por la
exportación a Excel con las mismas columnas y colores que la base actual.
"""

import calendar
import datetime
from decimal import Decimal
from io import BytesIO

from django.db.models import F, Prefetch, Q, Sum
from django.utils import timezone

from catalogos.models import mes_corto, quincena_de
from cuentas.models import clave_de
from pacientes.fonetica import normalizar

from .models import CERO, Pago, Pase, redondear

# Colores de la base actual (convención acordada en la reunión).
COLOR_EXCEL = {
    Pase.H_PAGADO: "00B050",     # verde: ya se pagó
    Pase.H_DIRECTO: "00B0F0",    # azul turquesa: el paciente pagó directo al médico
    Pase.H_POR_PAGAR: "8EA9DB",  # azul claro: entró al hospital, el hospital paga al médico
}


def quincena_actual(hoy: datetime.date | None = None) -> tuple[datetime.date, datetime.date]:
    hoy = hoy or timezone.localdate()
    if hoy.day <= 15:
        return hoy.replace(day=1), hoy.replace(day=15)
    ultimo = calendar.monthrange(hoy.year, hoy.month)[1]
    return hoy.replace(day=16), hoy.replace(day=ultimo)


def _fecha(valor, defecto):
    try:
        return datetime.date.fromisoformat(valor) if valor else defecto
    except ValueError:
        return defecto


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def filtros_desde(get) -> dict:
    desde_def, hasta_def = quincena_actual()
    desde = _fecha(get.get("desde"), desde_def)
    hasta = _fecha(get.get("hasta"), hasta_def)
    if hasta < desde:
        desde, hasta = hasta, desde
    return {
        "desde": desde,
        "hasta": hasta,
        "turno": _entero(get.get("turno")),
        "recepcionista": _entero(get.get("recepcionista")),
        "cajero": _entero(get.get("cajero")),
        "especialidad": _entero(get.get("especialidad")),
        "medico": _entero(get.get("medico")),
        "empresa": _entero(get.get("empresa")),
        "estado": get.get("estado", "") if get.get("estado", "") in dict(Pase.ESTADOS) else "",
        "honorario": get.get("honorario", "") if get.get("honorario", "") in dict(Pase.HONORARIO_ESTADOS) else "",
        "metodo": get.get("metodo", "") if get.get("metodo", "") in dict(Pago.METODOS) else "",
        "factura": get.get("factura", "") if get.get("factura", "") in ("con", "sin") else "",
        "q": (get.get("q") or "").strip(),
    }


def consulta(filtros: dict):
    qs = Pase.objects.filter(registro__fecha__range=(filtros["desde"], filtros["hasta"]))
    if filtros["turno"]:
        qs = qs.filter(registro__turno=filtros["turno"])
    if filtros["recepcionista"]:
        qs = qs.filter(registro__recepcionista_id=filtros["recepcionista"])
    if filtros["cajero"]:
        qs = qs.filter(cajero_id=filtros["cajero"])
    if filtros["especialidad"]:
        qs = qs.filter(especialidad_id=filtros["especialidad"])
    if filtros["medico"]:
        qs = qs.filter(medico_id=filtros["medico"])
    if filtros["empresa"]:
        qs = qs.filter(registro__empresa_id=filtros["empresa"])
    if filtros["estado"]:
        qs = qs.filter(estado=filtros["estado"])
    else:
        qs = qs.exclude(estado=Pase.CANCELADO)
    if filtros["honorario"]:
        qs = qs.filter(honorario_estado=filtros["honorario"])
    if filtros["metodo"]:
        qs = qs.filter(pagos__metodo=filtros["metodo"], pagos__cancelado=False).distinct()
    if filtros["factura"] == "con":
        qs = qs.filter(factura__isnull=False)
    elif filtros["factura"] == "sin":
        qs = qs.filter(factura__isnull=True)
    q = filtros["q"]
    if q:
        if q.isdigit():
            qs = qs.filter(Q(folio=int(q)) | Q(registro__paciente_id=int(q)))
        else:
            for palabra in normalizar(q).split():
                qs = qs.filter(
                    Q(registro__paciente__nombre_normalizado__contains=palabra) | Q(concepto__icontains=palabra)
                )
    return (
        qs.select_related(
            "registro__paciente", "registro__recepcionista__perfil", "registro__empresa",
            "registro__recomendacion", "especialidad", "medico", "cajero__perfil", "factura", "proveedor_externo",
        )
        .prefetch_related(Prefetch("pagos", queryset=Pago.objects.filter(cancelado=False)))
        .order_by("registro__fecha", "registro__turno", F("folio").asc(nulls_last=True), "id")
    )


def totales(qs) -> dict:
    por_metodo = {m: CERO for m, _ in Pago.METODOS}
    filas = (
        Pago.objects.filter(pase__in=qs.values("pk"), cancelado=False)
        .values("metodo").annotate(t=Sum("monto"))
    )
    for fila in filas:
        por_metodo[fila["metodo"]] = redondear(fila["t"] or CERO)
    agregados = qs.aggregate(total=Sum("total"), pagado=Sum("pagado"), maquila=Sum("costo_externo"))
    honorarios = {
        estado: redondear(qs.filter(honorario_estado=estado).aggregate(t=Sum("honorario"))["t"] or CERO)
        for estado in (Pase.H_POR_PAGAR, Pase.H_PAGADO, Pase.H_DIRECTO)
    }
    return {
        "total": redondear(agregados["total"] or CERO),
        "pagado": redondear(agregados["pagado"] or CERO),
        "maquila": redondear(agregados["maquila"] or CERO),
        "metodos": por_metodo,
        "tarjeta": por_metodo[Pago.DEBITO] + por_metodo[Pago.CREDITO],
        "honorarios": honorarios,
    }


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------

COLUMNAS = [
    ("No.", 6), ("RECEP", 7), ("TRNO", 5), ("QNA", 7), ("MES", 8), ("FECHA", 10),
    ("SERIE", 6), ("FACTURA", 10), ("SEM", 6), ("ID", 8), ("FOLIO", 9), ("PACIENTE", 34),
    ("DESCRIPCION", 30), ("MEDICO", 9), ("ESPECIALIDAD", 18), ("EMPRESA", 14), ("FECHA 2", 10),
    ("MES 2", 8), ("AUTORIZACION", 12), ("DESC %", 7), ("NOTA", 12), ("INGRESO", 11), ("GASTO", 11), ("HONORARIO", 11),
    ("CAJA MEDICOS", 11), ("TPV", 11), ("TRANSF", 11), ("ASEGURADORA", 12), ("M", 5),
    ("REFERENCIA", 12), ("RECIBO", 12), ("TITULAR", 14), ("DIRECCION", 18), ("RECOMENDACION", 18),
    ("CAJERO", 8), ("ESTADO", 14), ("OBSERVACIONES", 30),
]
COLUMNAS_DINERO = {"INGRESO", "GASTO", "HONORARIO", "CAJA MEDICOS", "TPV", "TRANSF", "ASEGURADORA"}


def filas_excel(qs):
    """Una fila de ingreso por pase, más una fila de gasto por honorario y otra por maquila."""
    numero = 0
    for pase in qs:
        registro = pase.registro
        paciente = registro.paciente
        montos = {m: CERO for m, _ in Pago.METODOS}
        referencias = []
        for pago in pase.pagos.all():
            montos[pago.metodo] += pago.monto
            if pago.referencia:
                referencias.append(pago.referencia)
        nota = ", ".join(
            etiqueta for metodo, etiqueta in (
                (Pago.TRANSFERENCIA, "TRANSF"), (Pago.DEBITO, "DEBITO"), (Pago.CREDITO, "CREDITO"),
                (Pago.ASEGURADORA, "ASEGURADORA"),
            ) if montos[metodo] > 0
        )
        base = {
            "RECEP": clave_de(registro.recepcionista),
            "TRNO": registro.turno,
            "QNA": quincena_de(registro.fecha),
            "MES": mes_corto(registro.fecha),
            "FECHA": registro.fecha,
            "SERIE": pase.factura.serie if pase.factura_id and pase.factura.numero else "",
            "FACTURA": pase.factura.numero if pase.factura_id and pase.factura.numero else (
                "SOLICITADA" if pase.factura_id else "SF"
            ),
            "ID": paciente.pk,
            "FOLIO": pase.folio or "",
            "PACIENTE": paciente.nombre_completo,
            "EMPRESA": registro.empresa.nombre,
            "TITULAR": registro.titular or paciente.titular,
            "DIRECCION": paciente.municipio,
            "RECOMENDACION": registro.recomendacion.nombre if registro.recomendacion_id else "",
            "CAJERO": clave_de(pase.cajero) if pase.cajero_id else "",
            "ESTADO": pase.get_estado_display(),
        }
        numero += 1
        yield None, {
            **base,
            "No.": numero,
            "DESCRIPCION": pase.concepto,
            "MEDICO": pase.medico.clave if pase.medico_id else "",
            "ESPECIALIDAD": pase.especialidad.nombre,
            "AUTORIZACION": pase.autorizacion,
            "DESC %": float(pase.descuento_pct) if pase.descuento_pct else "",
            "NOTA": nota,
            "INGRESO": montos[Pago.EFECTIVO],
            "TPV": montos[Pago.DEBITO] + montos[Pago.CREDITO],
            "TRANSF": montos[Pago.TRANSFERENCIA],
            "ASEGURADORA": montos[Pago.ASEGURADORA],
            "REFERENCIA": ", ".join(referencias),
            "OBSERVACIONES": "; ".join(filter(None, [
                registro.observaciones, pase.motivo_descuento and f"Descuento: {pase.motivo_descuento}",
                pase.motivo_cancelacion and f"Cancelado: {pase.motivo_cancelacion}",
            ])),
        }
        if pase.honorario_estado != Pase.H_NO_APLICA:
            numero += 1
            fecha2 = pase.honorario_fecha_pago or (registro.fecha if pase.honorario_estado == Pase.H_DIRECTO else None)
            yield pase.honorario_estado, {
                **base,
                "No.": numero,
                "SEM": pase.honorario_semana,
                "DESCRIPCION": pase.concepto,
                "MEDICO": pase.medico.clave if pase.medico_id else "",
                "ESPECIALIDAD": pase.especialidad.nombre,
                "FECHA 2": fecha2,
                "MES 2": mes_corto(fecha2) if fecha2 else "",
                # Si el paciente le pagó directo al médico (PP), el hospital no tiene gasto:
                # el honorario se anota solo como dato.
                "GASTO": pase.honorario if pase.honorario_estado != Pase.H_DIRECTO else "",
                "HONORARIO": pase.honorario,
                "CAJA MEDICOS": pase.honorario if pase.honorario_forma == "C" else "",
                "M": pase.clave_modalidad,
                "REFERENCIA": pase.honorario_referencia,
                "RECIBO": pase.honorario_recibo,
                "ESTADO": pase.get_honorario_estado_display(),
            }
        if pase.costo_externo > 0:
            numero += 1
            yield "MAQUILA", {
                **base,
                "No.": numero,
                "DESCRIPCION": pase.concepto,
                "MEDICO": pase.proveedor_externo.clave if pase.proveedor_externo_id else "",
                "ESPECIALIDAD": "MAQUILA",
                "GASTO": pase.costo_externo,
                "ESTADO": "Costo de maquila",
            }


def libro_excel(qs, filtros: dict, generado_por: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Concentrado"
    encabezado = Font(bold=True, color="FFFFFF")
    relleno_encabezado = PatternFill("solid", fgColor="1F4E79")
    nombres = [c for c, _ in COLUMNAS]
    hoja.append(nombres)
    for indice, (nombre, ancho) in enumerate(COLUMNAS, start=1):
        celda = hoja.cell(row=1, column=indice)
        celda.font = encabezado
        celda.fill = relleno_encabezado
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        hoja.column_dimensions[get_column_letter(indice)].width = ancho

    col_folio = nombres.index("FOLIO") + 1
    rellenos = {k: PatternFill("solid", fgColor=v) for k, v in COLOR_EXCEL.items()}
    for tipo, datos in filas_excel(qs):
        fila = []
        for nombre in nombres:
            valor = datos.get(nombre, "")
            if isinstance(valor, Decimal):
                valor = float(valor) if valor else ""
            fila.append(valor)
        hoja.append(fila)
        actual = hoja.max_row
        for indice, nombre in enumerate(nombres, start=1):
            celda = hoja.cell(row=actual, column=indice)
            if nombre in COLUMNAS_DINERO:
                celda.number_format = "#,##0.00"
            elif nombre in ("FECHA", "FECHA 2") and celda.value:
                celda.number_format = "dd/mm/yy"
        if tipo in rellenos:
            hoja.cell(row=actual, column=col_folio).fill = rellenos[tipo]

    hoja.freeze_panes = "L2"
    hoja.auto_filter.ref = hoja.dimensions

    resumen = libro.create_sheet("Resumen")
    t = totales(qs)
    resumen.append(["Concentrado Hospital Efrata"])
    resumen["A1"].font = Font(bold=True, size=13)
    resumen.append(["Periodo", f"{filtros['desde']:%d/%m/%Y} al {filtros['hasta']:%d/%m/%Y}"])
    resumen.append(["Generado", f"{timezone.localtime():%d/%m/%Y %H:%M} por {generado_por}"])
    resumen.append([])
    resumen.append(["Concepto", "Importe"])
    for metodo, etiqueta in Pago.METODOS:
        resumen.append([etiqueta, float(t["metodos"][metodo])])
    resumen.append(["Total cobrado", float(t["pagado"])])
    resumen.append([])
    resumen.append(["Honorarios por pagar (azul claro)", float(t["honorarios"][Pase.H_POR_PAGAR])])
    resumen.append(["Honorarios pagados (verde)", float(t["honorarios"][Pase.H_PAGADO])])
    resumen.append(["Pagado directo al médico (turquesa)", float(t["honorarios"][Pase.H_DIRECTO])])
    resumen.append(["Costo de maquila", float(t["maquila"])])
    for fila in resumen.iter_rows(min_row=6, min_col=2, max_col=2):
        for celda in fila:
            celda.number_format = "#,##0.00"
    resumen.column_dimensions["A"].width = 38
    resumen.column_dimensions["B"].width = 26

    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
