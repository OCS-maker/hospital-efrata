#!/usr/bin/env bash
# Prepara la demostración en GitHub Codespaces: dependencias, configuración,
# base de datos y datos ficticios. Corre una sola vez, al crear el codespace.
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install --no-cache-dir -r requirements.txt

if [ ! -f .env ]; then
  clave=$(python -c "import secrets; print(secrets.token_urlsafe(50))")
  printf 'SECRET_KEY=%s\nDEBUG=0\n' "$clave" > .env
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput -v0
python manage.py datos_demo --en-produccion || echo "Los datos de demostración ya estaban cargados."
