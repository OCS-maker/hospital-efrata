"""Búsqueda en el directorio y detección de pacientes repetidos."""

import datetime

from django.db import transaction
from django.db.models import Count, Q

from .fonetica import (
    PARTICULAS, fonetica_palabra, normalizar, palabras_foneticas, similitud_nombres,
    solo_digitos, telefono_normalizado,
)
from .models import Paciente


def buscar(texto: str, limite: int = 20) -> list[Paciente]:
    """Busca por ID, teléfono o nombre (tolera acentos y faltas de ortografía)."""
    texto = (texto or "").strip()
    if not texto:
        return []
    qs = Paciente.objects.select_related("empresa")
    compacto = texto.replace(" ", "").replace("-", "")
    if compacto.isdigit():
        if len(compacto) >= 7:
            tel = compacto[-10:]
            return list(
                qs.filter(activo=True).filter(Q(telefono__contains=tel) | Q(telefono_2__contains=tel))[:limite]
            )
        paciente = qs.filter(pk=int(compacto)).first()
        if paciente and not paciente.activo and paciente.fusionado_en_id:
            paciente = qs.filter(pk=paciente.fusionado_en_id).first()
        return [paciente] if paciente else []

    normal = normalizar(texto)
    condicion = Q()
    for palabra in normal.split():
        if palabra in PARTICULAS:
            continue
        clave = fonetica_palabra(palabra)
        condicion &= Q(clave_fonetica__contains=f" {clave}") | Q(nombre_normalizado__contains=palabra)
    if not condicion:
        return []
    candidatos = list(qs.filter(activo=True).filter(condicion)[:400])
    claves = palabras_foneticas(texto)

    def orden(p: Paciente):
        return (
            p.nombre_normalizado == normal,
            p.nombre_normalizado.startswith(normal),
            round(similitud_nombres(claves, palabras_foneticas(p.nombre_completo)), 2),
            -len(p.nombre_completo),
        )

    candidatos.sort(key=orden, reverse=True)
    return candidatos[:limite]


def posibles_duplicados(
    *, nombre: str, apellido_paterno: str, apellido_materno: str = "",
    fecha_nacimiento: datetime.date | None = None, telefono: str = "", curp: str = "",
    excluir_id: int | None = None, limite: int = 6,
) -> list[dict]:
    """Pacientes del directorio que podrían ser la misma persona.

    Nivel «alto»: casi seguro es el mismo (recepción debe elegirlo o confirmar
    que es otra persona). Nivel «medio»: parecido, solo se sugiere.
    """
    completo = " ".join([apellido_paterno, apellido_materno, nombre])
    claves = palabras_foneticas(completo)
    if not claves:
        return []

    def primera(texto):
        k = palabras_foneticas(texto)
        return k[0] if k else None

    p, m, n = primera(apellido_paterno), primera(apellido_materno), primera(nombre)

    def tiene(k):
        return Q(clave_fonetica__contains=f" {k} ")

    condicion = Q(pk__in=[])
    # Basta que coincidan dos de las tres partes: tolera un error en cualquiera.
    for a, b in ((p, n), (m, n), (p, m)):
        if a and b:
            condicion |= tiene(a) & tiene(b)
    if len(claves) == 1:
        condicion |= tiene(claves[0])
    tel = telefono_normalizado(telefono)
    if len(tel) >= 8:
        condicion |= Q(telefono=tel) | Q(telefono_2=tel)
    curp = (curp or "").strip().upper()
    if len(curp) == 18:
        condicion |= Q(curp=curp)

    qs = Paciente.objects.select_related("empresa").filter(activo=True).filter(condicion)
    if excluir_id:
        qs = qs.exclude(pk=excluir_id)

    resultados = []
    for cand in qs[:300]:
        sim = similitud_nombres(claves, palabras_foneticas(cand.nombre_completo))
        mismo_tel = bool(tel) and tel in (cand.telefono, cand.telefono_2)
        misma_fecha = bool(fecha_nacimiento) and cand.fecha_nacimiento == fecha_nacimiento
        fecha_distinta = bool(fecha_nacimiento and cand.fecha_nacimiento) and not misma_fecha
        misma_curp = bool(curp) and cand.curp == curp

        razones = []
        if misma_curp:
            razones.append("Misma CURP")
        if sim >= 0.99:
            razones.append("El nombre se escucha igual")
        elif sim >= 0.6:
            razones.append("Nombre parecido")
        if misma_fecha:
            razones.append("Misma fecha de nacimiento")
        if mismo_tel:
            razones.append("Mismo teléfono")
        if fecha_distinta and sim >= 0.6:
            razones.append("Fecha de nacimiento distinta")

        if misma_curp or (sim >= 0.99 and not fecha_distinta) or (sim >= 0.6 and (misma_fecha or mismo_tel)):
            nivel = "alto"
        elif sim >= 0.6 or (mismo_tel and sim >= 0.3):
            nivel = "medio"
        else:
            continue

        puntaje = sim + (2 if misma_curp else 0) + (0.5 if misma_fecha else 0) \
            + (0.4 if mismo_tel else 0) - (0.4 if fecha_distinta else 0)
        datos = cand.como_dict()
        datos.update({"razones": razones, "nivel": nivel, "puntaje": round(puntaje, 3)})
        resultados.append(datos)

    resultados.sort(key=lambda r: (r["nivel"] == "alto", r["puntaje"]), reverse=True)
    return resultados[:limite]


def grupos_duplicados(limite: int = 100) -> list[list[Paciente]]:
    """Grupos de pacientes activos cuyo nombre se escucha exactamente igual."""
    claves = (
        Paciente.objects.filter(activo=True).exclude(clave_fonetica="")
        .values("clave_fonetica").annotate(n=Count("id")).filter(n__gt=1)
        .order_by("-n", "clave_fonetica")[:limite]
    )
    grupos = []
    for fila in claves:
        miembros = list(
            Paciente.objects.filter(activo=True, clave_fonetica=fila["clave_fonetica"])
            .select_related("empresa").order_by("id")
        )
        grupos.append(miembros)
    return grupos


CAMPOS_A_COMPLETAR = [
    "fecha_nacimiento", "sexo", "curp", "telefono", "telefono_2", "email", "calle_numero",
    "colonia", "municipio", "codigo_postal", "referencia", "empresa", "aseguradora",
    "recomendacion", "tutor",
]


@transaction.atomic
def fusionar(principal: Paciente, duplicado: Paciente, actor) -> int:
    """Pasa todo el historial del duplicado al principal y desactiva el duplicado.

    Devuelve cuántos registros (visitas) se movieron. Los datos vacíos del
    principal se completan con los del duplicado.
    """
    from cuentas.models import registrar
    from operacion.models import Registro

    if principal.pk == duplicado.pk:
        raise ValueError("No puedes fusionar un paciente consigo mismo.")
    if not duplicado.activo:
        raise ValueError(f"El paciente {duplicado.pk} ya estaba fusionado o inactivo.")

    movidos = Registro.objects.filter(paciente=duplicado).update(paciente=principal)
    for campo in CAMPOS_A_COMPLETAR:
        if not getattr(principal, campo) and getattr(duplicado, campo):
            setattr(principal, campo, getattr(duplicado, campo))
    if duplicado.acepta_aviso_privacidad and not principal.acepta_aviso_privacidad:
        principal.acepta_aviso_privacidad = True
        principal.fecha_aviso_privacidad = duplicado.fecha_aviso_privacidad
    if duplicado.observaciones:
        principal.observaciones = "\n".join(
            filter(None, [principal.observaciones, f"[De ID {duplicado.pk}] {duplicado.observaciones}"])
        )
    principal.save()

    Paciente.objects.filter(fusionado_en=duplicado).update(fusionado_en=principal)
    duplicado.activo = False
    duplicado.fusionado_en = principal
    duplicado.save()

    registrar(
        actor, "FUSION_PACIENTE",
        f"Fusionó el ID {duplicado.pk} ({duplicado.nombre_completo}) en el ID {principal.pk} "
        f"({principal.nombre_completo}); {movidos} visita(s) movida(s).",
        principal,
    )
    return movidos


def solo_numero_id(texto: str) -> int | None:
    digitos = solo_digitos(texto)
    return int(digitos) if digitos else None
