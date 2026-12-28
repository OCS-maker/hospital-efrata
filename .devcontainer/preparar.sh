#!/usr/bin/env bash
# Prepara la demostración en GitHub Codespaces: dependencias, configuración,
# base de datos y datos ficticios. Corre al crear el codespace.
set -euo pipefail
cd "$(dirname "$0")/.."

# Entorno virtual propio, para no depender de los permisos del Python del sistema.
if ! .venv/bin/python -c "" 2>/dev/null; then
  rm -rf .venv
  python3 -m venv .venv
fi
PY=.venv/bin/python
"$PY" -m pip install --no-cache-dir --disable-pip-version-check -q -r requirements.txt

if [ ! -f .env ]; then
  clave=$("$PY" -c "import secrets; print(secrets.token_urlsafe(50))")
  printf 'SECRET_KEY=%s\nDEBUG=0\n' "$clave" > .env
fi

"$PY" manage.py migrate --noinput
"$PY" manage.py collectstatic --noinput -v0

if "$PY" manage.py shell -c "import sys; from pacientes.models import Paciente; sys.exit(0 if Paciente.objects.exists() else 1)"; then
  echo "La base ya tiene datos; no se vuelve a cargar la demostración."
else
  "$PY" manage.py datos_demo --en-produccion
fi
