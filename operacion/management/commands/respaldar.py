"""
Copia de seguridad de la base de datos.

    python manage.py respaldar                 # copia a respaldos/efrata-AAAAMMDD-HHMM.sqlite3
    python manage.py respaldar --conservar 60  # borra las copias más viejas y deja 60
    python manage.py respaldar --destino D:/Respaldos

Con SQLite usa la copia en caliente de SQLite: se puede correr mientras recepción
y caja trabajan. Con PostgreSQL usa pg_dump (debe estar instalado en el equipo).
Programa este comando todos los días (Programador de tareas de Windows o cron).
"""

import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone


class Command(BaseCommand):
    help = "Guarda una copia de la base de datos en la carpeta de respaldos."

    def add_arguments(self, parser):
        parser.add_argument("--destino", help="Carpeta destino (por omisión, CARPETA_RESPALDOS del .env o respaldos/)")
        parser.add_argument("--conservar", type=int, default=30,
                            help="Cuántas copias guardar; las más viejas se borran (0 = todas). Por omisión 30.")

    def handle(self, *args, **op):
        destino = Path(op["destino"] or settings.EFRATA_CARPETA_RESPALDOS)
        destino.mkdir(parents=True, exist_ok=True)
        sello = timezone.localtime().strftime("%Y%m%d-%H%M%S")

        if connection.vendor == "sqlite":
            archivo = destino / f"efrata-{sello}.sqlite3"
            origen = sqlite3.connect(str(settings.DATABASES["default"]["NAME"]))
            try:
                copia = sqlite3.connect(str(archivo))
                with copia:
                    origen.backup(copia)
                copia.close()
            finally:
                origen.close()
            patron = "efrata-*.sqlite3"
        elif connection.vendor == "postgresql":
            if not shutil.which("pg_dump"):
                raise CommandError("No encontré pg_dump. Instala las herramientas de PostgreSQL.")
            db = settings.DATABASES["default"]
            archivo = destino / f"efrata-{sello}.dump"
            entorno = {**os.environ, "PGPASSWORD": db.get("PASSWORD", "")}
            comando = ["pg_dump", "-Fc", "-f", str(archivo), "-h", db.get("HOST") or "localhost",
                       "-p", str(db.get("PORT") or 5432), "-U", db.get("USER", ""), db["NAME"]]
            resultado = subprocess.run(comando, env=entorno, capture_output=True, text=True)
            if resultado.returncode != 0:
                archivo.unlink(missing_ok=True)
                raise CommandError(f"pg_dump falló: {resultado.stderr.strip()}")
            patron = "efrata-*.dump"
        else:
            raise CommandError(f"No sé respaldar una base {connection.vendor}.")

        tamano = archivo.stat().st_size / 1024 / 1024
        self.stdout.write(self.style.SUCCESS(f"Respaldo guardado: {archivo} ({tamano:.1f} MB)"))

        if op["conservar"] > 0:
            copias = sorted(destino.glob(patron))
            for vieja in copias[:-op["conservar"]]:
                vieja.unlink()
                self.stdout.write(f"Borré la copia vieja {vieja.name}")
