"""
Importa el directorio de pacientes desde el Excel actual, conservando cada ID.

    python manage.py importar_directorio directorio.xlsx --prueba     # solo revisa, no guarda
    python manage.py importar_directorio directorio.xlsx              # importa
    python manage.py importar_directorio directorio.xlsx --hoja DIRECTORIO

La primera fila debe tener los encabezados. Se reconocen nombres como
ID, PACIENTE / NOMBRE, APELLIDO PATERNO, APELLIDO MATERNO, EMPRESA, ASEGURADORA,
TITULAR, DIRECCION, MUNICIPIO, COLONIA, TELEFONO(S), EMAIL / CORREO y
FECHA DE NACIMIENTO (no importan acentos ni mayúsculas).

Si el nombre viene en una sola columna se toma como «PATERNO MATERNO NOMBRE(S)»,
igual que en la base actual; con --nombre-primero se lee «NOMBRE(S) PATERNO MATERNO».
"""

import datetime
import re

from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction

from catalogos.models import Empresa
from pacientes.fonetica import PARTICULAS, limpiar_nombre, quitar_acentos
from pacientes.models import Paciente, fecha_desde_texto

ALIAS = {
    "id": ["ID", "ID PACIENTE", "NO PACIENTE", "NUMERO", "NUM", "CLAVE PACIENTE", "EXPEDIENTE"],
    "completo": ["PACIENTE", "NOMBRE COMPLETO", "NOMBRE DEL PACIENTE", "NOMBRE Y APELLIDOS"],
    "nombre": ["NOMBRE", "NOMBRES", "NOMBRE S"],
    "paterno": ["APELLIDO PATERNO", "PATERNO", "A PATERNO", "AP PATERNO", "PRIMER APELLIDO"],
    "materno": ["APELLIDO MATERNO", "MATERNO", "A MATERNO", "AP MATERNO", "SEGUNDO APELLIDO"],
    "empresa": ["EMPRESA", "CONVENIO"],
    "aseguradora": ["ASEGURADORA", "SEGURO"],
    "titular": ["TITULAR"],
    "direccion": ["DIRECCION", "DOMICILIO", "CALLE", "CALLE Y NUMERO"],
    "municipio": ["MUNICIPIO", "DELEGACION", "ALCALDIA", "CIUDAD"],
    "colonia": ["COLONIA"],
    "cp": ["CP", "C P", "CODIGO POSTAL"],
    "telefono": ["TELEFONO", "TELEFONOS", "TEL", "CELULAR", "WHATSAPP", "TELEFONO 1"],
    "telefono_2": ["TELEFONO 2", "TEL 2", "OTRO TELEFONO"],
    "email": ["EMAIL", "E MAIL", "CORREO", "CORREO ELECTRONICO"],
    "nacimiento": ["FECHA DE NACIMIENTO", "FECHA NACIMIENTO", "FECHA NAC", "F NAC", "NACIMIENTO"],
    "sexo": ["SEXO", "GENERO"],
    "curp": ["CURP"],
}


def _clave_encabezado(texto) -> str:
    texto = quitar_acentos(str(texto or "").upper())
    return re.sub(r"[^A-Z0-9]+", " ", texto).strip()


def separar_nombre(completo: str, nombre_primero: bool = False) -> tuple[str, str, str]:
    """«DE LA CRUZ PEREZ JUAN CARLOS» -> ("DE LA CRUZ", "PEREZ", "JUAN CARLOS")."""
    palabras = limpiar_nombre(completo).split()
    if not palabras:
        return "", "", ""

    def tomar_apellido(lista):
        partes = []
        while lista and lista[0] in PARTICULAS and len(lista) > 1:
            partes.append(lista.pop(0))
        if lista:
            partes.append(lista.pop(0))
        return " ".join(partes)

    if nombre_primero:
        if len(palabras) == 1:
            return "", "", palabras[0]
        # El nombre son todas las palabras antes de los dos últimos apellidos.
        invertidas = list(reversed(palabras))
        materno = tomar_apellido_inverso(invertidas)
        paterno = tomar_apellido_inverso(invertidas) if len(invertidas) > 1 else ""
        if not paterno:
            paterno, materno = materno, ""
        return paterno, materno, " ".join(reversed(invertidas))

    paterno = tomar_apellido(palabras)
    materno = tomar_apellido(palabras) if len(palabras) > 1 else ""
    nombre = " ".join(palabras)
    if not nombre:  # solo había dos palabras: «PEREZ JUAN»
        nombre, materno = materno, ""
    return paterno, materno, nombre


def tomar_apellido_inverso(invertidas: list[str]) -> str:
    partes = [invertidas.pop(0)]
    while invertidas and invertidas[0] in PARTICULAS:
        partes.insert(0, invertidas.pop(0))
    return " ".join(partes)


def telefonos(texto) -> list[str]:
    digitos = re.sub(r"[^\d/,;|]+", "", str(texto or ""))
    encontrados = []
    for grupo in re.split(r"[/,;|]", digitos):
        if len(grupo) >= 10:
            encontrados.append(grupo[-10:])
    if not encontrados:
        solo = re.sub(r"\D", "", str(texto or ""))
        encontrados = [solo[i:i + 10] for i in range(0, len(solo) - 9, 10)]
    return encontrados


def fecha(valor):
    if isinstance(valor, datetime.datetime):
        return valor.date()
    if isinstance(valor, datetime.date):
        return valor
    if isinstance(valor, (int, float)) and 1 < valor < 80000:  # número de serie de Excel
        return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(valor))
    return fecha_desde_texto(str(valor or ""))


class Command(BaseCommand):
    help = "Importa el directorio de pacientes desde un archivo de Excel (.xlsx) conservando los ID."

    def add_arguments(self, parser):
        parser.add_argument("archivo", help="Ruta del archivo .xlsx")
        parser.add_argument("--hoja", help="Nombre de la hoja (por omisión, la primera)")
        parser.add_argument("--prueba", "--dry-run", action="store_true", dest="prueba",
                            help="Revisa el archivo y muestra el resumen sin guardar nada")
        parser.add_argument("--nombre-primero", action="store_true",
                            help="El nombre completo viene como NOMBRE(S) PATERNO MATERNO")
        parser.add_argument("--actualizar", action="store_true",
                            help="Si el ID ya existe, completa sus datos vacíos en lugar de saltarlo")

    def handle(self, *args, **op):
        try:
            from openpyxl import load_workbook
        except ImportError as error:  # pragma: no cover
            raise CommandError("Falta openpyxl: pip install -r requirements.txt") from error
        try:
            libro = load_workbook(op["archivo"], read_only=True, data_only=True)
        except (OSError, ValueError) as error:
            raise CommandError(f"No se pudo abrir el archivo: {error}") from error
        if op["hoja"]:
            if op["hoja"] not in libro.sheetnames:
                raise CommandError(f"No existe la hoja «{op['hoja']}». Hojas: {', '.join(libro.sheetnames)}")
            hoja = libro[op["hoja"]]
        else:
            hoja = libro.worksheets[0]

        filas = hoja.iter_rows(values_only=True)
        try:
            encabezados = [_clave_encabezado(c) for c in next(filas)]
        except StopIteration:
            raise CommandError("La hoja está vacía.") from None
        columnas = {}
        for campo, alias in ALIAS.items():
            for i, encabezado in enumerate(encabezados):
                if encabezado in alias and campo not in columnas:
                    columnas[campo] = i
        if "completo" not in columnas and not {"nombre", "paterno"} <= columnas.keys():
            if "nombre" in columnas:
                columnas["completo"] = columnas.pop("nombre")
            else:
                raise CommandError(
                    "No encontré la columna del nombre. Debe llamarse PACIENTE, NOMBRE o "
                    "NOMBRE + APELLIDO PATERNO + APELLIDO MATERNO."
                )
        self.stdout.write("Columnas reconocidas: " + ", ".join(
            f"{campo}={encabezados[i]}" for campo, i in sorted(columnas.items(), key=lambda x: x[1])
        ))

        resumen = {"creados": 0, "actualizados": 0, "saltados": 0, "vacios": 0, "errores": []}
        posibles = []
        with transaction.atomic():
            vistos = {}
            for numero, fila in enumerate(filas, start=2):
                def valor(campo):
                    i = columnas.get(campo)
                    return fila[i] if i is not None and i < len(fila) else None

                if "completo" in columnas and not ({"nombre", "paterno"} <= columnas.keys()):
                    paterno, materno, nombre = separar_nombre(str(valor("completo") or ""), op["nombre_primero"])
                else:
                    paterno = limpiar_nombre(str(valor("paterno") or ""))
                    materno = limpiar_nombre(str(valor("materno") or ""))
                    nombre = limpiar_nombre(str(valor("nombre") or ""))
                if not (nombre or paterno):
                    resumen["vacios"] += 1
                    continue
                try:
                    self._guardar_fila(numero, valor, paterno, materno, nombre, op, resumen, vistos, posibles)
                except (ValueError, TypeError) as error:
                    resumen["errores"].append(f"Fila {numero}: {error}")

            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    for sql in connection.ops.sequence_reset_sql(no_style(), [Paciente]):
                        cursor.execute(sql)
            if op["prueba"]:
                transaction.set_rollback(True)

        self.stdout.write(
            f"Creados: {resumen['creados']} · Actualizados: {resumen['actualizados']} · "
            f"Saltados (ID ya existía): {resumen['saltados']} · Filas vacías: {resumen['vacios']}"
        )
        for error in resumen["errores"][:50]:
            self.stdout.write(self.style.ERROR(error))
        if posibles:
            self.stdout.write(self.style.WARNING(
                f"{len(posibles)} nombre(s) se escuchan igual que otro del archivo. Revísalos después en "
                "Pacientes → Posibles duplicados:"
            ))
            for linea in posibles[:40]:
                self.stdout.write(f"  {linea}")
        if op["prueba"]:
            self.stdout.write(self.style.WARNING("Modo prueba: no se guardó nada."))
        else:
            self.stdout.write(self.style.SUCCESS("Importación terminada."))

    def _guardar_fila(self, numero, valor, paterno, materno, nombre, op, resumen, vistos, posibles):
        id_texto = str(valor("id") or "").strip()
        pk = int(float(id_texto)) if re.fullmatch(r"\d+(\.0+)?", id_texto) else None
        tels = telefonos(valor("telefono"))
        tel2 = telefonos(valor("telefono_2"))
        direccion = limpiar_nombre(str(valor("direccion") or "")) if valor("direccion") else ""
        municipio = limpiar_nombre(str(valor("municipio") or ""))
        calle = str(valor("direccion") or "").strip().upper()
        # En la base actual la columna DIRECCION suele traer solo el municipio.
        if direccion and not municipio and not re.search(r"\d", calle) and len(direccion.split()) <= 4:
            municipio, calle = direccion, ""
        empresa_nombre = str(valor("empresa") or "").strip().upper()
        empresa = Empresa.particular()
        if empresa_nombre and empresa_nombre != Empresa.PARTICULAR:
            empresa, _ = Empresa.objects.get_or_create(nombre=empresa_nombre[:120])
        texto_sexo = quitar_acentos(str(valor("sexo") or "")).strip().upper()
        if texto_sexo.startswith(("HOM", "MAS")) or texto_sexo == "H":
            sexo = "H"
        elif texto_sexo.startswith(("MUJ", "FEM")) or texto_sexo in ("M", "F"):
            sexo = "M"
        else:
            sexo = ""
        datos = {
            "nombre": nombre or "SIN NOMBRE",
            "apellido_paterno": paterno,
            "apellido_materno": materno,
            "fecha_nacimiento": fecha(valor("nacimiento")),
            "sexo": sexo,
            "telefono": tels[0] if tels else "",
            "telefono_2": (tel2[0] if tel2 else (tels[1] if len(tels) > 1 else "")),
            "email": str(valor("email") or "").strip().lower()[:254],
            "curp": str(valor("curp") or "").strip().upper()[:18],
            "calle_numero": calle[:200],
            "colonia": limpiar_nombre(str(valor("colonia") or ""))[:100],
            "municipio": municipio[:100],
            "codigo_postal": re.sub(r"\D", "", str(valor("cp") or ""))[:5],
            "empresa": empresa,
            "aseguradora": str(valor("aseguradora") or "").strip().upper()[:100],
            "titular": limpiar_nombre(str(valor("titular") or "")) or "MISMO",
        }

        existente = Paciente.objects.filter(pk=pk).first() if pk else None
        if existente:
            if not op["actualizar"]:
                resumen["saltados"] += 1
                return
            for campo, nuevo in datos.items():
                if nuevo and not getattr(existente, campo):
                    setattr(existente, campo, nuevo)
            existente.save()
            resumen["actualizados"] += 1
            paciente = existente
        else:
            paciente = Paciente(pk=pk, **datos)
            paciente.save()
            resumen["creados"] += 1

        clave = paciente.clave_fonetica
        if clave and clave in vistos:
            posibles.append(f"ID {vistos[clave]} y ID {paciente.pk}: {paciente.nombre_completo}")
        else:
            vistos[clave] = paciente.pk
