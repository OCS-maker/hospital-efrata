import datetime

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from catalogos.models import Empresa, Recomendacion

from .fonetica import clave_fonetica, limpiar_nombre, normalizar, telefono_normalizado


class Paciente(models.Model):
    """Directorio de pacientes. Cada paciente tiene un ID único que se usa en todo el sistema."""

    SEXOS = [("M", "Mujer"), ("H", "Hombre")]

    id = models.AutoField("ID", primary_key=True)
    nombre = models.CharField("nombre(s)", max_length=100)
    apellido_paterno = models.CharField("apellido paterno", max_length=100)
    apellido_materno = models.CharField("apellido materno", max_length=100, blank=True)
    nombre_completo = models.CharField(max_length=320, editable=False, db_index=True)
    nombre_normalizado = models.CharField(max_length=320, editable=False, db_index=True)
    clave_fonetica = models.CharField(max_length=320, editable=False, db_index=True)

    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)
    sexo = models.CharField(max_length=1, choices=SEXOS, blank=True)
    curp = models.CharField("CURP", max_length=18, blank=True, db_index=True)

    telefono = models.CharField("teléfono / WhatsApp", max_length=20, blank=True, db_index=True)
    telefono_2 = models.CharField("otro teléfono", max_length=20, blank=True)
    email = models.EmailField("correo electrónico", blank=True)

    calle_numero = models.CharField("calle y número", max_length=150, blank=True)
    colonia = models.CharField(max_length=100, blank=True)
    municipio = models.CharField(max_length=100, blank=True)
    codigo_postal = models.CharField("C.P.", max_length=5, blank=True)
    referencia = models.CharField(
        max_length=150, blank=True, help_text="Referencia del domicilio o clave de zona.",
    )

    empresa = models.ForeignKey(
        Empresa, null=True, blank=True, on_delete=models.SET_NULL, related_name="pacientes",
        help_text="Particular, empresa o aseguradora habitual.",
    )
    aseguradora = models.CharField(max_length=120, blank=True)
    titular = models.CharField(
        max_length=150, blank=True, default="MISMO",
        help_text="Titular de la póliza o del convenio. «MISMO» si es el propio paciente.",
    )
    recomendacion = models.ForeignKey(
        Recomendacion, null=True, blank=True, on_delete=models.SET_NULL,
        verbose_name="¿cómo nos conoció?",
    )
    tutor = models.CharField(
        "padre, madre o tutor", max_length=150, blank=True,
        help_text="Obligatorio para menores de edad.",
    )

    acepta_aviso_privacidad = models.BooleanField("aceptó el aviso de privacidad", default=False)
    fecha_aviso_privacidad = models.DateTimeField(null=True, blank=True, editable=False)
    observaciones = models.TextField(blank=True)

    activo = models.BooleanField(default=True)
    fusionado_en = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="duplicados",
        help_text="Si este registro era un duplicado, apunta al paciente que se conserva.",
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre_completo"]
        verbose_name = "paciente"
        verbose_name_plural = "pacientes (directorio)"
        permissions = [("fusionar_pacientes", "Puede fusionar pacientes duplicados")]

    def __str__(self):
        return f"{self.id} · {self.nombre_completo}"

    def save(self, *args, **kwargs):
        self.nombre = limpiar_nombre(self.nombre)
        self.apellido_paterno = limpiar_nombre(self.apellido_paterno)
        self.apellido_materno = limpiar_nombre(self.apellido_materno)
        # Igual que en el concentrado: APELLIDOS y después NOMBRE(S).
        self.nombre_completo = " ".join(
            p for p in [self.apellido_paterno, self.apellido_materno, self.nombre] if p
        )
        self.nombre_normalizado = normalizar(self.nombre_completo)
        self.clave_fonetica = clave_fonetica(self.nombre_completo)
        self.telefono = telefono_normalizado(self.telefono)
        self.telefono_2 = telefono_normalizado(self.telefono_2)
        self.curp = (self.curp or "").strip().upper()
        self.municipio = limpiar_nombre(self.municipio)
        self.colonia = limpiar_nombre(self.colonia)
        self.titular = limpiar_nombre(self.titular) or "MISMO"
        self.tutor = limpiar_nombre(self.tutor)
        self.email = (self.email or "").strip().lower()
        if self.acepta_aviso_privacidad and not self.fecha_aviso_privacidad:
            self.fecha_aviso_privacidad = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("pacientes:detalle", args=[self.pk])

    @property
    def edad(self) -> int | None:
        if not self.fecha_nacimiento:
            return None
        hoy = timezone.localdate()
        n = self.fecha_nacimiento
        return hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))

    @property
    def es_menor(self) -> bool:
        return self.edad is not None and self.edad < 18

    @property
    def edad_texto(self) -> str:
        if self.fecha_nacimiento is None:
            return ""
        if self.edad and self.edad >= 1:
            return f"{self.edad} años" if self.edad != 1 else "1 año"
        meses = (timezone.localdate() - self.fecha_nacimiento).days // 30
        return f"{meses} meses" if meses != 1 else "1 mes"

    @property
    def domicilio(self) -> str:
        partes = [self.calle_numero, self.colonia, self.municipio]
        if self.codigo_postal:
            partes.append(f"C.P. {self.codigo_postal}")
        return ", ".join(p for p in partes if p)

    def como_dict(self) -> dict:
        """Datos que usan las pantallas de recepción y caja."""
        return {
            "id": self.id,
            "nombre_completo": self.nombre_completo,
            "nombre": self.nombre,
            "apellido_paterno": self.apellido_paterno,
            "apellido_materno": self.apellido_materno,
            "edad": self.edad_texto,
            "es_menor": self.es_menor,
            "fecha_nacimiento": self.fecha_nacimiento.strftime("%d/%m/%Y") if self.fecha_nacimiento else "",
            "sexo": self.get_sexo_display(),
            "telefono": self.telefono,
            "municipio": self.municipio,
            "empresa_id": self.empresa_id,
            "empresa": self.empresa.nombre if self.empresa else Empresa.PARTICULAR,
            "titular": self.titular,
            "recomendacion_id": self.recomendacion_id,
            "acepta_aviso_privacidad": self.acepta_aviso_privacidad,
            "tutor": self.tutor,
            "url": self.get_absolute_url(),
        }


def fecha_desde_texto(texto: str) -> datetime.date | None:
    """Acepta 2026-01-31, 31/01/2026 o 31-01-26."""
    texto = (texto or "").strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None
