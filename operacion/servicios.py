"""
Reglas de negocio de recepción, caja, corte, honorarios y facturas.

Las vistas solo traducen formularios a llamadas de este módulo; aquí viven las
validaciones que protegen el dinero (folios únicos, nada de cobrar dos veces,
cortes cerrados que ya no se tocan).
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from catalogos.models import (
    ConfiguracionHospital, Empresa, Especialidad, Estudio, Medico, fecha_operativa,
    siguiente_folio, turno_actual,
)
from cuentas import roles
from cuentas.models import clave_de, registrar
from pacientes.fonetica import limpiar_nombre

from .models import (
    CERO, ConceptoPase, CorteCaja, Factura, MovimientoCaja, Pago, Pase, Registro, redondear,
)


class ErrorOperacion(Exception):
    """Error de negocio con un mensaje listo para mostrarse al usuario."""


def a_decimal(valor, campo: str = "monto") -> Decimal:
    texto = str(valor if valor is not None else "").replace(",", "").replace("$", "").strip()
    try:
        numero = Decimal(texto or "0")
    except (InvalidOperation, ValueError):
        raise ErrorOperacion(f"El {campo} «{valor}» no es un número válido.") from None
    if not numero.is_finite():
        raise ErrorOperacion(f"El {campo} «{valor}» no es un número válido.")
    return redondear(numero)


def pesos(valor) -> str:
    return f"${redondear(valor):,.2f}"


# --------------------------------------------------------------------------
# Recepción
# --------------------------------------------------------------------------

@transaction.atomic
def crear_registro(
    *, recepcionista, paciente, servicios: list[dict], empresa=None, titular: str = "",
    recomendacion=None, observaciones: str = "", actor=None,
) -> Registro:
    """Registra la visita y sus servicios. No toca dinero: caja cobra después.

    ``servicios`` = [{"especialidad_id", "medico_id", "estudios": [ids],
    "conceptos_libres": [{"descripcion", "precio"}]}]. Los precios siempre
    salen del catálogo, nunca del navegador.
    """
    if not servicios:
        raise ErrorOperacion("Agrega al menos un servicio antes de enviar a caja.")
    if not paciente.activo:
        raise ErrorOperacion("Ese paciente está inactivo o se fusionó con otro. Búscalo de nuevo.")
    if len(servicios) > 20:
        raise ErrorOperacion("Son demasiados servicios para un solo registro.")

    ahora = timezone.now()
    registro = Registro.objects.create(
        paciente=paciente,
        empresa=empresa or paciente.empresa or Empresa.particular(),
        titular=limpiar_nombre(titular) or paciente.titular or "MISMO",
        recomendacion=recomendacion or paciente.recomendacion,
        recepcionista=recepcionista,
        turno=turno_actual(ahora),
        fecha=fecha_operativa(ahora),
        observaciones=(observaciones or "").strip()[:1000],
    )

    for orden, servicio in enumerate(servicios):
        especialidad = Especialidad.objects.filter(pk=servicio.get("especialidad_id"), activo=True).first()
        if especialidad is None:
            raise ErrorOperacion("Elige el área de cada servicio.")
        medico = None
        if servicio.get("medico_id"):
            medico = Medico.objects.filter(pk=servicio["medico_id"], activo=True).first()
            if medico is None:
                raise ErrorOperacion("El médico elegido ya no está activo. Elige otro.")

        ids = [int(i) for i in servicio.get("estudios") or []]
        estudios = {e.pk: e for e in Estudio.objects.filter(pk__in=ids, activo=True).select_related(
            "medico_sugerido", "proveedor_externo")}
        if len(estudios) != len(set(ids)):
            raise ErrorOperacion("Uno de los estudios ya no está disponible. Recarga la página.")
        elegidos = [estudios[i] for i in dict.fromkeys(ids)]
        for estudio in elegidos:
            if estudio.especialidad_id != especialidad.pk:
                raise ErrorOperacion(f"{estudio.nombre} no pertenece a {especialidad.nombre}.")

        libres = []
        for concepto in servicio.get("conceptos_libres") or []:
            # Conserva números y medidas («PARACETAMOL 500 MG»); solo quita espacios de más.
            descripcion = " ".join(str(concepto.get("descripcion", "")).upper().split())[:200]
            precio = a_decimal(concepto.get("precio"), "precio")
            if not descripcion:
                raise ErrorOperacion("Escribe la descripción del concepto libre.")
            if precio < 0:
                raise ErrorOperacion("El precio no puede ser negativo.")
            libres.append((descripcion, precio))

        if not elegidos and not libres:
            raise ErrorOperacion(f"Agrega al menos un estudio en {especialidad.nombre}.")

        if medico is None:
            medico = next((e.medico_sugerido for e in elegidos if e.medico_sugerido_id), None)
        costo = sum((e.precio for e in elegidos), CERO) + sum((p for _, p in libres), CERO)
        honorario = sum((e.honorario_medico for e in elegidos), CERO)
        costo_externo = sum((e.costo_externo for e in elegidos), CERO)
        proveedor = next((e.proveedor_externo for e in elegidos if e.proveedor_externo_id), None)

        pase = Pase(
            registro=registro,
            orden=orden,
            especialidad=especialidad,
            medico=medico,
            concepto=", ".join([e.nombre for e in elegidos] + [d for d, _ in libres])[:300],
            precio_manual=bool(libres),
            costo=redondear(costo),
            honorario=redondear(honorario),
            honorario_estado=Pase.H_POR_PAGAR if honorario > 0 else Pase.H_NO_APLICA,
            costo_externo=redondear(costo_externo),
            proveedor_externo=proveedor,
        )
        pase.calcular_total()
        pase.save()
        ConceptoPase.objects.bulk_create(
            [
                ConceptoPase(
                    pase=pase, estudio=e, descripcion=e.nombre, precio=e.precio,
                    honorario=e.honorario_medico, costo_externo=e.costo_externo,
                )
                for e in elegidos
            ]
            + [ConceptoPase(pase=pase, descripcion=d, precio=p) for d, p in libres]
        )

    resumen = "; ".join(f"{p.especialidad.nombre}: {p.concepto}" for p in registro.pases.all())
    registrar(
        actor or recepcionista, "REGISTRO",
        f"Registró {registro.numero} · ID {paciente.pk} {paciente.nombre_completo} · {resumen}",
        registro,
    )
    return registro


# --------------------------------------------------------------------------
# Caja
# --------------------------------------------------------------------------

@dataclass
class LineaCobro:
    pase_id: int
    descuento_pct: Decimal = CERO
    motivo_descuento: str = ""
    paga_directo_medico: bool = False
    honorario: Decimal | None = None
    autorizacion: str = ""
    anticipo: bool = False
    pagos: list[tuple[str, Decimal, str]] = field(default_factory=list)


@transaction.atomic
def cobrar(*, registro_id: int, cajero, lineas: list[LineaCobro], actor=None) -> list[Pase]:
    """Cobra los pases indicados y les asigna folio.

    Todo ocurre en una sola transacción: si algo falla no se guarda ningún
    pago ni se consume ningún folio. Si dos cajas intentan cobrar el mismo
    registro, la segunda recibe un aviso en lugar de cobrar dos veces.
    """
    if not cajero.has_perm(roles.P_COBRAR):
        raise ErrorOperacion("Tu usuario no tiene permiso para cobrar.")
    registro = Registro.objects.select_for_update().select_related("paciente").filter(pk=registro_id).first()
    if registro is None:
        raise ErrorOperacion("Ese registro no existe.")
    if registro.estado not in (Registro.PENDIENTE, Registro.PARCIAL):
        raise ErrorOperacion(
            f"{registro.numero} ya está {registro.get_estado_display().lower()}. Recarga la cola."
        )
    if not lineas:
        raise ErrorOperacion("Selecciona al menos un servicio para cobrar.")

    pendientes = {
        p.pk: p
        for p in registro.pases.select_for_update().exclude(estado__in=[Pase.CANCELADO, Pase.PAGADO])
    }
    config = ConfiguracionHospital.obtener()
    puede_autorizar = cajero.has_perm(roles.P_CANCELAR) or cajero.has_perm(roles.P_CIERRE)
    metodos_validos = {m for m, _ in Pago.METODOS}
    ahora = timezone.now()
    fecha, turno = fecha_operativa(ahora), turno_actual(ahora)

    cobrados = []
    vistos = set()
    for linea in lineas:
        if linea.pase_id in vistos:
            raise ErrorOperacion("Un servicio aparece dos veces en el cobro.")
        vistos.add(linea.pase_id)
        pase = pendientes.get(linea.pase_id)
        if pase is None:
            raise ErrorOperacion("Uno de los servicios ya se cobró o se canceló. Recarga la cola.")

        if pase.folio is None and pase.pagado == 0:
            descuento = redondear(linea.descuento_pct)
            if descuento < 0 or descuento > 100:
                raise ErrorOperacion("El descuento debe estar entre 0 y 100 %.")
            if descuento > config.descuento_maximo_caja and not puede_autorizar:
                raise ErrorOperacion(
                    f"Un descuento mayor a {config.descuento_maximo_caja:g} % lo autoriza Cierre y facturación."
                )
            motivo = (linea.motivo_descuento or "").strip()
            if descuento > 0 and not motivo:
                raise ErrorOperacion(f"Escribe el motivo del descuento en {pase.concepto}.")
            pase.descuento_pct = descuento
            pase.motivo_descuento = motivo[:150]
            if linea.honorario is not None:
                if linea.honorario < 0:
                    raise ErrorOperacion("El honorario no puede ser negativo.")
                pase.honorario = redondear(linea.honorario)
            pase.paga_directo_medico = linea.paga_directo_medico and pase.honorario > 0
            if linea.paga_directo_medico and pase.honorario <= 0:
                raise ErrorOperacion(f"Escribe el honorario que el paciente le paga al médico en {pase.concepto}.")
            if pase.paga_directo_medico:
                pase.honorario_estado = Pase.H_DIRECTO
            else:
                pase.honorario_estado = Pase.H_POR_PAGAR if pase.honorario > 0 else Pase.H_NO_APLICA
            pase.calcular_total()
            pase.autorizacion = (linea.autorizacion or "").strip()[:60]

        pagos = []
        for metodo, monto, referencia in linea.pagos:
            if metodo not in metodos_validos:
                raise ErrorOperacion("Forma de pago no válida.")
            monto = redondear(monto)
            if monto < 0:
                raise ErrorOperacion("Un pago no puede ser negativo.")
            if monto > 0:
                pagos.append((metodo, monto, (referencia or "").strip()[:60]))
        recibido = sum((m for _, m, _ in pagos), CERO)
        saldo = pase.total - pase.pagado
        if recibido > saldo:
            raise ErrorOperacion(f"En {pase.concepto} el pago ({pesos(recibido)}) es mayor que el saldo ({pesos(saldo)}).")
        if recibido < saldo:
            if not linea.anticipo:
                raise ErrorOperacion(
                    f"En {pase.concepto} faltan {pesos(saldo - recibido)}. Si es un anticipo, márcalo como anticipo."
                )
            if recibido == 0:
                raise ErrorOperacion(f"Escribe el monto del anticipo de {pase.concepto}.")

        for metodo, monto, referencia in pagos:
            Pago.objects.create(
                pase=pase, metodo=metodo, monto=monto, referencia=referencia,
                cajero=cajero, fecha=fecha, turno=turno,
            )
        pase.pagado = redondear(pase.pagado + recibido)
        pase.estado = Pase.PAGADO if pase.pagado >= pase.total else Pase.PARCIAL
        if pase.folio is None:
            pase.folio = siguiente_folio()
            pase.cajero = cajero
            pase.cobrado_en = ahora
            pase.fecha_cobro = fecha
            pase.turno_cobro = turno
        pase.save()
        cobrados.append(pase)

    registro.actualizar_estado()
    detalle = ", ".join(f"folio {p.folio} {pesos(p.pagado)}" for p in cobrados)
    registrar(actor or cajero, "COBRO", f"Cobró {registro.numero} ({registro.paciente.nombre_completo}): {detalle}", registro)
    return cobrados


def impedimento_para_cancelar(usuario, pase: Pase) -> str:
    """Por qué `usuario` no puede cancelar `pase` ("" si sí puede).

    Un servicio cobrado solo lo cancela Cierre y facturación, y solo mientras su cobro
    no esté en un corte cerrado, no tenga factura emitida ni honorario pagado."""
    if pase.estado == Pase.CANCELADO:
        return "Ese servicio ya estaba cancelado."
    cobrado = pase.folio is not None or pase.pagado > 0
    if cobrado:
        if not usuario.has_perm(roles.P_CANCELAR):
            return "Un servicio cobrado solo lo cancela Cierre y facturación."
    elif not (
        usuario.has_perm(roles.P_CANCELAR) or usuario.has_perm(roles.P_COBRAR)
        or usuario.pk == pase.registro.recepcionista_id
    ):
        return "No puedes cancelar este registro."
    if cobrado and pase.pagos.filter(cancelado=False, corte__isnull=False).exists():
        return "Su cobro ya entró en un corte cerrado; no se puede cancelar."
    if pase.factura_id and pase.factura.estado == Factura.EMITIDA:
        return "Tiene una factura emitida; primero cancela la factura."
    if pase.honorario_estado == Pase.H_PAGADO:
        return "El honorario ya se pagó al médico; no se puede cancelar."
    return ""


@transaction.atomic
def cancelar_pase(*, pase_id: int, usuario, motivo: str, actor=None) -> Pase:
    """Cancela un servicio. Si ya se cobró, solo Cierre y facturación puede hacerlo
    y solo mientras no haya entrado en un corte cerrado."""
    pase = Pase.objects.select_for_update().select_related("registro__paciente", "factura").filter(pk=pase_id).first()
    if pase is None:
        raise ErrorOperacion("Ese servicio no existe.")
    if pase.estado == Pase.CANCELADO:
        raise ErrorOperacion("Ese servicio ya estaba cancelado.")
    motivo = (motivo or "").strip()
    if len(motivo) < 5:
        raise ErrorOperacion("Escribe el motivo de la cancelación (mínimo 5 letras).")

    impedimento = impedimento_para_cancelar(usuario, pase)
    if impedimento:
        raise ErrorOperacion(impedimento)

    pagos = pase.pagos.filter(cancelado=False)
    devuelto = pase.pagado
    pagos.update(cancelado=True)
    pase.estado = Pase.CANCELADO
    pase.pagado = CERO
    pase.cancelado_por = usuario
    pase.cancelado_en = timezone.now()
    pase.motivo_cancelacion = motivo[:200]
    pase.save()

    registro = pase.registro
    if registro.actualizar_estado() == Registro.CANCELADO:
        registro.cancelado_por = usuario
        registro.cancelado_en = pase.cancelado_en
        registro.motivo_cancelacion = motivo[:200]
        registro.save(update_fields=["cancelado_por", "cancelado_en", "motivo_cancelacion"])

    folio = f"folio {pase.folio}" if pase.folio else "sin folio"
    extra = f"; se devuelven {pesos(devuelto)}" if devuelto else ""
    registrar(actor or usuario, "CANCELACION",
              f"Canceló {pase.concepto} ({folio}) de {registro.numero}{extra}. Motivo: {motivo}", pase)
    return pase


def cancelar_registro(*, registro_id: int, usuario, motivo: str, actor=None) -> Registro:
    registro = Registro.objects.get(pk=registro_id)
    with transaction.atomic():
        for pase in registro.pases.exclude(estado=Pase.CANCELADO):
            cancelar_pase(pase_id=pase.pk, usuario=usuario, motivo=motivo, actor=actor)
    registro.refresh_from_db()
    return registro


@transaction.atomic
def registrar_impresion(*, pases: list[Pase], usuario, actor=None) -> None:
    """Cuenta cada impresión. La segunda en adelante sale marcada como REIMPRESIÓN."""
    ids = [p.pk for p in pases]
    reimpresos = [p.folio for p in pases if p.impresiones > 0]
    Pase.objects.filter(pk__in=ids).update(impresiones=F("impresiones") + 1)
    if reimpresos:
        registrar(actor or usuario, "REIMPRESION", f"Reimprimió los folios {', '.join(map(str, reimpresos))}.")


# --------------------------------------------------------------------------
# Corte de caja
# --------------------------------------------------------------------------

def resumen_corte(fecha, turno) -> dict:
    """Lo cobrado en un turno que todavía no entra en un corte cerrado."""
    pagos = list(
        Pago.objects.filter(fecha=fecha, turno=turno, corte__isnull=True, cancelado=False)
        .select_related("pase__registro__paciente", "pase__especialidad", "cajero")
        .order_by("creado")
    )
    salidas = list(
        MovimientoCaja.objects.filter(fecha=fecha, turno=turno, corte__isnull=True)
        .select_related("usuario", "pase").order_by("creado")
    )
    totales = {m: CERO for m, _ in Pago.METODOS}
    por_cajero = defaultdict(lambda: {m: CERO for m, _ in Pago.METODOS})
    for pago in pagos:
        totales[pago.metodo] += pago.monto
        por_cajero[clave_de(pago.cajero)][pago.metodo] += pago.monto
    total_salidas = sum((s.monto for s in salidas), CERO)
    directo_medico = (
        Pase.objects.filter(fecha_cobro=fecha, turno_cobro=turno, honorario_estado=Pase.H_DIRECTO)
        .exclude(estado=Pase.CANCELADO).aggregate(t=Sum("honorario"))["t"] or CERO
    )
    directo_medico = redondear(directo_medico)
    cajeros = [
        {"clave": clave, "totales": t, "total": sum(t.values(), CERO)} for clave, t in sorted(por_cajero.items())
    ]
    return {
        "fecha": fecha,
        "turno": turno,
        "pagos": pagos,
        "salidas": salidas,
        "totales": totales,
        "total_tarjeta": totales[Pago.DEBITO] + totales[Pago.CREDITO],
        "total_cobrado": sum(totales.values(), CERO),
        "total_salidas": total_salidas,
        "efectivo_neto": totales[Pago.EFECTIVO] - total_salidas,
        "directo_medico": directo_medico,
        "por_cajero": cajeros,
        "numero_pagos": len(pagos),
    }


@transaction.atomic
def cerrar_corte(
    *, fecha, turno: int, usuario, fondo_inicial, efectivo_contado, observaciones: str = "", actor=None,
) -> CorteCaja:
    if not usuario.has_perm(roles.P_CIERRE):
        raise ErrorOperacion("Solo quien tiene permiso de cierre puede cerrar el corte.")
    fondo = a_decimal(fondo_inicial, "fondo inicial")
    contado = a_decimal(efectivo_contado, "efectivo contado")
    if fondo < 0 or contado < 0:
        raise ErrorOperacion("Las cantidades no pueden ser negativas.")
    resumen = resumen_corte(fecha, turno)
    if not resumen["pagos"] and not resumen["salidas"]:
        raise ErrorOperacion("No hay cobros pendientes de corte en ese turno.")
    t = resumen["totales"]
    esperado = fondo + t[Pago.EFECTIVO] - resumen["total_salidas"]
    corte = CorteCaja.objects.create(
        fecha=fecha, turno=turno, realizado_por=usuario,
        fondo_inicial=fondo,
        total_efectivo=t[Pago.EFECTIVO],
        total_debito=t[Pago.DEBITO],
        total_credito=t[Pago.CREDITO],
        total_transferencia=t[Pago.TRANSFERENCIA],
        total_aseguradora=t[Pago.ASEGURADORA],
        total_salidas=resumen["total_salidas"],
        efectivo_esperado=esperado,
        efectivo_contado=contado,
        diferencia=contado - esperado,
        numero_pagos=resumen["numero_pagos"],
        observaciones=(observaciones or "").strip()[:1000],
    )
    Pago.objects.filter(pk__in=[p.pk for p in resumen["pagos"]]).update(corte=corte)
    MovimientoCaja.objects.filter(pk__in=[s.pk for s in resumen["salidas"]]).update(corte=corte)
    registrar(
        actor or usuario, "CORTE",
        f"Cerró el corte del {fecha:%d/%m/%Y} turno {turno}: efectivo esperado {pesos(esperado)}, "
        f"contado {pesos(contado)}, diferencia {pesos(contado - esperado)}.",
        corte,
    )
    return corte


# --------------------------------------------------------------------------
# Honorarios médicos
# --------------------------------------------------------------------------

@transaction.atomic
def pagar_honorarios(
    *, pase_ids: list[int], usuario, fecha_pago, semana: str, forma: str,
    referencia: str = "", recibo: str = "", actor=None,
) -> int:
    """Marca honorarios como pagados (pasan de azul claro a verde)."""
    if not usuario.has_perm(roles.P_HONORARIOS):
        raise ErrorOperacion("No tienes permiso para registrar pagos a médicos.")
    if forma not in dict(Pase.FORMAS_PAGO_MEDICO):
        raise ErrorOperacion("Elige cómo se pagó: banco, efectivo de caja o cheque.")
    if fecha_pago is None:
        raise ErrorOperacion("Escribe la fecha de pago.")
    ids = set(pase_ids)
    if not ids:
        raise ErrorOperacion("Selecciona al menos un honorario.")
    pases = list(
        Pase.objects.select_for_update().select_related("medico")
        .filter(pk__in=ids, honorario_estado=Pase.H_POR_PAGAR, estado__in=[Pase.PAGADO, Pase.PARCIAL])
    )
    if len(pases) != len(ids):
        raise ErrorOperacion("Algunos honorarios ya estaban pagados o el servicio no se ha cobrado. Recarga la página.")

    ahora = timezone.now()
    for pase in pases:
        pase.honorario_estado = Pase.H_PAGADO
        pase.honorario_fecha_pago = fecha_pago
        pase.honorario_semana = (semana or "").strip().upper()[:10]
        pase.honorario_forma = forma
        pase.honorario_referencia = (referencia or "").strip()[:60]
        pase.honorario_recibo = (recibo or "").strip().upper()[:60]
        pase.honorario_pagado_por = usuario
        pase.save(update_fields=[
            "honorario_estado", "honorario_fecha_pago", "honorario_semana", "honorario_forma",
            "honorario_referencia", "honorario_recibo", "honorario_pagado_por",
        ])
        if forma == "C" and pase.honorario > 0:
            MovimientoCaja.objects.create(
                pase=pase,
                concepto=f"Honorario {pase.medico.clave if pase.medico else ''} folio {pase.folio}".strip(),
                monto=pase.honorario, usuario=usuario,
                fecha=fecha_operativa(ahora), turno=turno_actual(ahora),
            )
    total = sum((p.honorario for p in pases), CERO)
    registrar(
        actor or usuario, "HONORARIOS",
        f"Pagó {len(pases)} honorario(s) por {pesos(total)} ({dict(Pase.FORMAS_PAGO_MEDICO)[forma]}): "
        f"folios {', '.join(str(p.folio) for p in pases)}.",
    )
    return len(pases)


# --------------------------------------------------------------------------
# Facturas
# --------------------------------------------------------------------------

RFC_VALIDO = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$")


@transaction.atomic
def capturar_factura(*, pase_ids: list[int], usuario, datos: dict, actor=None) -> Factura:
    if not usuario.has_perm(roles.P_FACTURAR):
        raise ErrorOperacion("Tu usuario no tiene permiso para capturar facturas.")
    ids = set(pase_ids)
    if not ids:
        raise ErrorOperacion("Selecciona los pases que se van a facturar.")
    pases = list(
        Pase.objects.select_for_update().filter(pk__in=ids, factura__isnull=True, folio__isnull=False)
        .exclude(estado=Pase.CANCELADO)
    )
    if len(pases) != len(ids):
        raise ErrorOperacion("Algún pase ya tiene factura o no se ha cobrado. Recarga la página.")

    rfc = re.sub(r"\s+", "", (datos.get("rfc") or "")).upper()
    if not RFC_VALIDO.match(rfc):
        raise ErrorOperacion("El RFC no tiene un formato válido (12 o 13 caracteres).")
    razon = (datos.get("razon_social") or "").strip().upper()
    if not razon:
        raise ErrorOperacion("Escribe el nombre o razón social tal como aparece en la constancia fiscal.")
    cp = re.sub(r"\D", "", datos.get("codigo_postal") or "")
    if len(cp) != 5:
        raise ErrorOperacion("El código postal fiscal debe tener 5 dígitos.")
    regimen = datos.get("regimen_fiscal") or "605"
    uso = datos.get("uso_cfdi") or "D01"
    if regimen not in dict(Factura.REGIMENES) or uso not in dict(Factura.USOS_CFDI):
        raise ErrorOperacion("Régimen fiscal o uso del CFDI no válido.")
    serie = (datos.get("serie") or "B").strip().upper()[:5]
    numero = (datos.get("numero") or "").strip().upper()[:20]
    if numero and Factura.objects.filter(serie=serie, numero=numero).exists():
        raise ErrorOperacion(f"Ya existe la factura {serie}-{numero}.")

    factura = Factura.objects.create(
        serie=serie, numero=numero,
        fecha=datos.get("fecha") or (timezone.localdate() if numero else None),
        rfc=rfc, razon_social=razon[:200], regimen_fiscal=regimen, uso_cfdi=uso,
        codigo_postal=cp, email=(datos.get("email") or "").strip().lower()[:254],
        total=sum((p.pagado for p in pases), CERO),
        estado=Factura.EMITIDA if numero else Factura.SOLICITADA,
        notas=(datos.get("notas") or "").strip()[:1000],
        capturada_por=usuario,
    )
    Pase.objects.filter(pk__in=ids).update(factura=factura)
    registrar(actor or usuario, "FACTURA",
              f"Capturó {factura} para los folios {', '.join(str(p.folio) for p in pases)} ({pesos(factura.total)}).",
              factura)
    return factura


@transaction.atomic
def emitir_factura(*, factura_id: int, usuario, serie: str, numero: str, fecha, actor=None) -> Factura:
    if not usuario.has_perm(roles.P_FACTURAR):
        raise ErrorOperacion("Tu usuario no tiene permiso para capturar facturas.")
    factura = Factura.objects.select_for_update().get(pk=factura_id)
    if factura.estado != Factura.SOLICITADA:
        raise ErrorOperacion("Solo se puede registrar el número de una factura solicitada.")
    serie = (serie or "B").strip().upper()[:5]
    numero = (numero or "").strip().upper()[:20]
    if not numero:
        raise ErrorOperacion("Escribe el número de factura.")
    if Factura.objects.filter(serie=serie, numero=numero).exclude(pk=factura.pk).exists():
        raise ErrorOperacion(f"Ya existe la factura {serie}-{numero}.")
    factura.serie, factura.numero = serie, numero
    factura.fecha = fecha or timezone.localdate()
    factura.estado = Factura.EMITIDA
    factura.save()
    registrar(actor or usuario, "FACTURA", f"Registró la emisión de la factura {factura}.", factura)
    return factura


@transaction.atomic
def cancelar_factura(*, factura_id: int, usuario, motivo: str, actor=None) -> Factura:
    if not usuario.has_perm(roles.P_FACTURAR):
        raise ErrorOperacion("Tu usuario no tiene permiso para capturar facturas.")
    factura = Factura.objects.select_for_update().get(pk=factura_id)
    if factura.estado == Factura.CANCELADA:
        raise ErrorOperacion("La factura ya estaba cancelada.")
    motivo = (motivo or "").strip()
    if len(motivo) < 5:
        raise ErrorOperacion("Escribe el motivo de la cancelación.")
    factura.estado = Factura.CANCELADA
    factura.notas = "\n".join(filter(None, [factura.notas, f"Cancelada: {motivo}"]))
    factura.save()
    factura.pases.update(factura=None)
    registrar(actor or usuario, "FACTURA", f"Canceló la factura {factura}. Motivo: {motivo}", factura)
    return factura
