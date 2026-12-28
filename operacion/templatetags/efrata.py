from decimal import Decimal, InvalidOperation

from django import template
from django.utils import timezone

from catalogos.models import MESES_LARGOS

register = template.Library()


@register.filter
def moneda(valor):
    """1246.5 -> $1,246.50"""
    try:
        numero = Decimal(valor or 0)
    except (InvalidOperation, TypeError, ValueError):
        return valor
    signo = "-" if numero < 0 else ""
    return f"{signo}${abs(numero):,.2f}"


@register.filter
def numero(valor):
    try:
        return f"{Decimal(valor or 0):,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return valor


@register.filter
def fecha_larga(valor):
    """1 de enero de 2026"""
    if not valor:
        return ""
    if hasattr(valor, "hour"):
        valor = timezone.localtime(valor)
    return f"{valor.day} de {MESES_LARGOS[valor.month - 1]} de {valor.year}"


@register.filter
def hora12(valor):
    """7:09:33 p. m."""
    if not valor:
        return ""
    valor = timezone.localtime(valor)
    sufijo = "a. m." if valor.hour < 12 else "p. m."
    hora = valor.hour % 12 or 12
    return f"{hora}:{valor:%M:%S} {sufijo}"


@register.filter
def get(diccionario, clave):
    try:
        return diccionario.get(clave)
    except AttributeError:
        return None


@register.simple_tag
def qr_svg(url, clase="qr"):
    """Código QR en SVG, generado en el servidor (sin servicios externos)."""
    if not url:
        return ""
    import segno
    from django.utils.safestring import mark_safe

    codigo = segno.make(url, error="m")
    svg = codigo.svg_inline(scale=1, border=0, dark="#000", omitsize=True, svgclass=clase)
    return mark_safe(svg.replace("<svg ", '<svg role="img" aria-label="Código QR" ', 1))


@register.simple_tag
def icono(nombre, clase=""):
    """<svg> del juego de íconos del sistema."""
    from django.templatetags.static import static
    from django.utils.html import format_html

    return format_html(
        '<svg class="icono {}" aria-hidden="true" focusable="false"><use href="{}#{}"></use></svg>',
        clase, static("img/iconos.svg"), nombre,
    )


@register.filter
def icono_aviso(etiquetas):
    if "exito" in etiquetas:
        return "check"
    if "error" in etiquetas or "advertencia" in etiquetas:
        return "alerta"
    return "info"


@register.filter
def clave(usuario):
    """Clave corta del usuario (p. ej. «MGR»)."""
    from cuentas.models import clave_de

    return clave_de(usuario) if usuario else ""


@register.filter
def telefono(valor):
    """5512345678 -> 55 1234 5678"""
    digitos = "".join(c for c in str(valor or "") if c.isdigit())
    if len(digitos) == 10:
        return f"{digitos[:2]} {digitos[2:6]} {digitos[6:]}"
    return valor or ""


@register.filter
def porcentaje(valor):
    """Decimal('12.50') -> 12.5"""
    try:
        numero = Decimal(valor or 0).normalize()
    except (InvalidOperation, TypeError, ValueError):
        return valor
    return f"{numero:f}"
