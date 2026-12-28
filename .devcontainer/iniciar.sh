#!/usr/bin/env bash
# Arranca el sistema en el puerto 8000; Codespaces lo abre en una pestaña nueva.
set -euo pipefail
cd "$(dirname "$0")/.."

if curl -s -o /dev/null http://127.0.0.1:8000/robots.txt; then
  echo "El sistema ya está corriendo en el puerto 8000 (pestaña «Puertos»)."
  exit 0
fi

echo "Hospital Efrata · demostración con datos ficticios"
echo "Usuarios: recepcion, caja, cierre, contabilidad, admin · contraseña: Efrata-Demo-2026"
exec .venv/bin/python -m waitress --listen=0.0.0.0:8000 --threads=8 efrata.wsgi:application
