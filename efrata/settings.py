"""
Configuración del sistema de Recepción y Caja del Hospital Efrata.

Los valores sensibles o que cambian entre equipos se leen de variables de
entorno o de un archivo ``.env`` en la raíz del proyecto (ver ``.env.example``).
"""

import os
import sys
from pathlib import Path

from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent


def _cargar_env(ruta: Path) -> None:
    """Carga un archivo .env sencillo (CLAVE=valor) sin dependencias externas."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        valor = valor.strip().strip('"').strip("'")
        os.environ.setdefault(clave.strip(), valor)


_cargar_env(BASE_DIR / ".env")


def env(clave: str, default: str = "") -> str:
    return os.environ.get(clave, default)


def env_bool(clave: str, default: bool = False) -> bool:
    valor = os.environ.get(clave)
    if valor is None:
        return default
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


def env_lista(clave: str, default: str = "") -> list[str]:
    return [v.strip() for v in env(clave, default).split(",") if v.strip()]


TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"

DEBUG = env_bool("DEBUG", False)

SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    if DEBUG or TESTING:
        SECRET_KEY = "solo-para-desarrollo-no-usar-en-produccion"
    else:
        raise RuntimeError(
            "Falta SECRET_KEY. Copia .env.example a .env y genera una clave con: "
            "python -c \"import secrets; print(secrets.token_urlsafe(50))\""
        )

ALLOWED_HOSTS = env_lista("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_lista("CSRF_TRUSTED_ORIGINS")

# Demostración en GitHub Codespaces: acepta la dirección que GitHub da al puerto.
_DOMINIO_CODESPACES = env("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN")
if env("CODESPACES") == "true" and _DOMINIO_CODESPACES:
    ALLOWED_HOSTS.append(f".{_DOMINIO_CODESPACES}")
    CSRF_TRUSTED_ORIGINS.append(f"https://*.{_DOMINIO_CODESPACES}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "cuentas",
    "catalogos",
    "pacientes",
    "operacion",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "cuentas.middleware.SesionInactivaMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "cuentas.middleware.SitioPrivadoMiddleware",
]

ROOT_URLCONF = "efrata.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.csp",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "cuentas.context_processors.usuario_actual",
            ],
        },
    },
]

WSGI_APPLICATION = "efrata.wsgi.application"

# --- Base de datos ---------------------------------------------------------
# Por defecto SQLite (un solo archivo, ideal para un servidor en la red local
# del hospital). Para PostgreSQL define DB_ENGINE=postgresql y las variables
# DB_NAME, DB_USER, DB_PASSWORD, DB_HOST y DB_PORT (requiere `pip install psycopg`).
if env("DB_ENGINE", "sqlite") == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "efrata"),
            "USER": env("DB_USER", "efrata"),
            "PASSWORD": env("DB_PASSWORD"),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": Path(env("SQLITE_PATH", str(BASE_DIR / "datos" / "efrata.sqlite3"))),
            "OPTIONS": {
                # IMMEDIATE: cada transacción toma el candado de escritura al
                # iniciar, así dos cajeras nunca obtienen el mismo folio.
                "transaction_mode": "IMMEDIATE",
                "timeout": 20,
                "init_command": (
                    "PRAGMA journal_mode=WAL;"
                    "PRAGMA synchronous=NORMAL;"
                    "PRAGMA foreign_keys=ON;"
                ),
            },
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Contraseñas y sesiones ------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "cuentas:login"
LOGIN_REDIRECT_URL = "inicio"
LOGOUT_REDIRECT_URL = "cuentas:login"

# La sesión dura como máximo un turno y se cierra al cerrar el navegador.
SESSION_COOKIE_AGE = int(env("SESION_HORAS", "10")) * 3600
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
# Minutos sin actividad antes de cerrar la sesión (equipos compartidos).
EFRATA_MINUTOS_INACTIVIDAD = int(env("MINUTOS_INACTIVIDAD", "60"))
# Intentos fallidos de inicio de sesión antes de bloquear 15 minutos.
EFRATA_INTENTOS_LOGIN = int(env("INTENTOS_LOGIN", "5"))

# --- HTTPS (actívalo cuando el servidor tenga certificado) ------------------
if env_bool("HTTPS", False):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("HSTS_SEGUNDOS", "0"))
if env_bool("DETRAS_DE_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Política de seguridad de contenido: solo recursos propios del sistema.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}

# --- Idioma y zona horaria -------------------------------------------------
LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True

# --- Archivos estáticos ----------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG or TESTING
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# --- Respaldos -------------------------------------------------------------
EFRATA_CARPETA_RESPALDOS = Path(env("CARPETA_RESPALDOS", str(BASE_DIR / "respaldos")))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["consola"], "level": "WARNING"},
    "loggers": {"efrata": {"handlers": ["consola"], "level": "INFO", "propagate": False}},
}

from django.contrib.messages import constants as _mensajes  # noqa: E402

MESSAGE_TAGS = {
    _mensajes.DEBUG: "info",
    _mensajes.INFO: "info",
    _mensajes.SUCCESS: "exito",
    _mensajes.WARNING: "advertencia",
    _mensajes.ERROR: "error",
}
if TESTING:
    # Las pruebas provocan 403 y 409 a propósito; no hace falta verlos en pantalla.
    LOGGING["loggers"]["django.request"] = {"level": "ERROR"}
