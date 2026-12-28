"""
Normalización de nombres en español para encontrar pacientes repetidos.

El problema de la reunión: «Sánchez» escrito con Z (o sin acento) se registraba
como otro paciente. Aquí cada nombre se convierte en una «clave fonética» que
suena igual aunque se escriba distinto:

    SÁNCHEZ, SANCHEZ, SANCHES        -> SANCES
    GONZÁLEZ, GONZALES, GONSALEZ     -> GONSALES
    HERNÁNDEZ, ERNANDEZ, HERNANDES   -> ERNANDES
    VELÁZQUEZ, VELASQUEZ, BELAZQUEZ  -> BELASKES
    YESENIA, LLESENIA                -> YESENIA
"""

import re
import unicodedata
from difflib import SequenceMatcher

# Palabras que no distinguen a una persona (se ignoran al comparar).
PARTICULAS = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "E", "MC", "MAC", "VAN", "VON", "DA", "DI"}

# Abreviaturas comunes en el directorio.
ABREVIATURAS = {
    "MA": "MARIA",
    "MAR": "MARIA",
    "GPE": "GUADALUPE",
    "FCO": "FRANCISCO",
    "JE": "JOSE",
    "JS": "JESUS",
    "ALEJ": "ALEJANDRO",
}


def quitar_acentos(texto: str) -> str:
    """Quita acentos y diéresis. La Ñ se vuelve N (solo para comparar)."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def limpiar_nombre(texto: str) -> str:
    """Forma en que se guarda un nombre: MAYÚSCULAS, sin acentos, conservando la Ñ.

    Igual que en la credencial del INE. Guardar siempre igual ya evita muchos
    duplicados (SÁNCHEZ y Sanchez quedan como SANCHEZ).
    """
    texto = (texto or "").upper().replace("Ñ", "\0")
    texto = quitar_acentos(texto).replace("\0", "Ñ")
    texto = re.sub(r"[^A-ZÑ' -]+", " ", texto)
    texto = re.sub(r"\s*-\s*", "-", texto)
    return re.sub(r"\s+", " ", texto).strip(" -'")


def normalizar(texto: str) -> str:
    """MAYÚSCULAS, sin acentos ni Ñ, solo letras y espacios (para buscar)."""
    texto = quitar_acentos((texto or "").upper())
    texto = re.sub(r"[^A-Z ]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def fonetica_palabra(palabra: str) -> str:
    """Clave fonética de una sola palabra ya normalizada (A-Z)."""
    t = ABREVIATURAS.get(palabra, palabra)
    t = t.replace("PH", "F")
    t = t.replace("CH", "#")          # se protege la CH
    t = t.replace("LL", "Y")
    t = re.sub(r"QU(?=[EI])", "K", t)
    t = t.replace("QU", "K").replace("Q", "K")
    t = re.sub(r"C(?=[EI])", "S", t)
    t = t.replace("C", "K")
    t = re.sub(r"GU(?=[EI])", "G", t)  # RODRIGUEZ = RODRIGEZ
    t = t.replace("Z", "S").replace("V", "B").replace("W", "U")
    # G, J y X se confunden al escribir: RODRIGES = RODRIGUEZ, GIMENA = JIMENA = XIMENA.
    t = t.replace("X", "G").replace("J", "G")
    t = t.replace("H", "")
    t = re.sub(r"Y(?![AEIOU])", "I", t)
    t = t.replace("#", "C")
    t = re.sub(r"(.)\1+", r"\1", t)   # RR -> R, SS -> S, NN -> N
    return t


def palabras_foneticas(texto: str) -> list[str]:
    """Claves fonéticas de las palabras significativas de un nombre, en orden."""
    claves = []
    for palabra in normalizar(texto).split():
        if palabra in PARTICULAS or len(palabra) < 2 and palabra not in ABREVIATURAS:
            continue
        clave = fonetica_palabra(palabra)
        if clave:
            claves.append(clave)
    return claves


def clave_fonetica(texto: str) -> str:
    """Clave guardada en la base: palabras ordenadas, rodeadas de espacios.

    Los espacios a los lados permiten buscar una palabra completa con
    ``clave_fonetica__contains=" SANCES "`` y el orden alfabético hace que
    «PEREZ JUAN» y «JUAN PEREZ» tengan la misma clave.
    """
    claves = sorted(set(palabras_foneticas(texto)))
    return f" {' '.join(claves)} " if claves else ""


def solo_digitos(texto: str) -> str:
    return re.sub(r"\D+", "", texto or "")


def telefono_normalizado(texto: str) -> str:
    """Últimos 10 dígitos (quita lada internacional 52 / 044 / 045)."""
    digitos = solo_digitos(texto)
    return digitos[-10:] if len(digitos) > 10 else digitos


def similitud_nombres(a: list[str], b: list[str]) -> float:
    """Qué tanto se parecen dos nombres (0 a 1), tolerando una letra de más o de menos."""
    if not a or not b:
        return 0.0
    restantes = list(b)
    coincidencias = 0.0
    for palabra in a:
        mejor, indice = 0.0, -1
        for i, otra in enumerate(restantes):
            if palabra == otra:
                mejor, indice = 1.0, i
                break
            r = SequenceMatcher(None, palabra, otra).ratio()
            if r > mejor:
                mejor, indice = r, i
        if mejor >= 0.8 and indice >= 0:
            coincidencias += 1.0 if mejor == 1.0 else 0.85
            restantes.pop(indice)
    return coincidencias / max(len(a), len(b))
