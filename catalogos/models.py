import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F
from django.utils import timezone


class Especialidad(models.Model):
    """Área a la que va el paciente: laboratorio, rayos X, pediatría…"""

    nombre = models.CharField(max_length=80, unique=True)
    orden = models.PositiveIntegerField(default=0, help_text="Orden en las listas.")
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "área / especialidad"
        verbose_name_plural = "áreas / especialidades"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = self.nombre.strip().upper()
        super().save(*args, **kwargs)


class Medico(models.Model):
    """Médico tratante o proveedor externo (maquila)."""

    clave = models.CharField(
        max_length=12, unique=True,
        help_text="Clave corta que aparece en el pase, p. ej. RSAL.",
    )
    nombre = models.CharField(max_length=150)
    especialidades = models.ManyToManyField(Especialidad, blank=True, related_name="medicos")
    es_proveedor_externo = models.BooleanField(
        "proveedor externo (maquila)", default=False,
        help_text="Laboratorio u otro proveedor al que se envían estudios.",
    )
    telefono = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["clave"]
        verbose_name = "médico / proveedor"
        verbose_name_plural = "médicos / proveedores"

    def __str__(self):
        return f"{self.clave} · {self.nombre}"

    def save(self, *args, **kwargs):
        self.clave = self.clave.strip().upper()
        super().save(*args, **kwargs)


class Estudio(models.Model):
    """Servicio o estudio con su precio: lo que aparece en «Precios y preparaciones»."""

    clave = models.CharField(max_length=20, blank=True)
    nombre = models.CharField(max_length=150)
    especialidad = models.ForeignKey(Especialidad, on_delete=models.PROTECT, related_name="estudios")
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    medico_sugerido = models.ForeignKey(
        Medico, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Se propone al registrar; recepción puede cambiarlo.",
    )
    honorario_medico = models.DecimalField(
        "honorario médico", max_digits=10, decimal_places=2, default=Decimal("0"),
        help_text="Lo que se paga al médico por este estudio (gasto).",
    )
    costo_externo = models.DecimalField(
        "costo de maquila", max_digits=10, decimal_places=2, default=Decimal("0"),
        help_text="Costo del proveedor externo, si el estudio se manda a maquilar.",
    )
    proveedor_externo = models.ForeignKey(
        Medico, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        limit_choices_to={"es_proveedor_externo": True},
    )
    preparacion = models.TextField(
        "preparación", blank=True,
        help_text="Indicaciones para el paciente (ayuno, horario, qué llevar).",
    )
    tiempo_entrega = models.CharField("tiempo de entrega", max_length=80, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["especialidad__orden", "nombre"]
        verbose_name = "estudio / servicio"
        verbose_name_plural = "estudios / servicios (precios)"
        constraints = [
            models.UniqueConstraint(fields=["especialidad", "nombre"], name="estudio_unico_por_area"),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.especialidad})"

    def save(self, *args, **kwargs):
        self.nombre = self.nombre.strip().upper()
        self.clave = self.clave.strip().upper()
        super().save(*args, **kwargs)


class Empresa(models.Model):
    """Particular, empresa con convenio o aseguradora."""

    PARTICULAR = "PARTICULAR"
    TIPOS = [
        ("PARTICULAR", "Particular"),
        ("EMPRESA", "Empresa con convenio"),
        ("ASEGURADORA", "Aseguradora"),
    ]
    nombre = models.CharField(max_length=120, unique=True)
    tipo = models.CharField(max_length=12, choices=TIPOS, default="EMPRESA")
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "empresa / aseguradora"
        verbose_name_plural = "empresas / aseguradoras"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = self.nombre.strip().upper()
        super().save(*args, **kwargs)

    @classmethod
    def particular(cls):
        obj, _ = cls.objects.get_or_create(nombre=cls.PARTICULAR, defaults={"tipo": "PARTICULAR"})
        return obj


class Recomendacion(models.Model):
    """¿Cómo conoció el paciente al hospital? (Facebook, pasando, médico…)"""

    nombre = models.CharField(max_length=80, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "recomendación"
        verbose_name_plural = "recomendaciones (¿cómo nos conoció?)"

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        self.nombre = self.nombre.strip().upper()
        super().save(*args, **kwargs)


class ConfiguracionHospital(models.Model):
    """Datos que se imprimen en el pase y horarios de los turnos. Solo existe un registro."""

    nombre = models.CharField(max_length=120, default="Hospital Efrata")
    direccion = models.CharField(
        "dirección", max_length=250,
        default="Av. Venustiano Carranza 142, Col. Paseos de Santa María, Cuautitlán, Méx. C.P. 54800",
    )
    telefonos = models.CharField("teléfonos", max_length=120, default="55 5870 4781 · 55 5870 4805")
    rfc = models.CharField("RFC", max_length=20, default="GHE081222255")
    whatsapp_facturacion = models.CharField(
        "WhatsApp de facturación", max_length=40, default="55 7537 8363", blank=True,
    )
    url_facturacion = models.URLField(
        "liga para solicitar factura", blank=True,
        help_text="Si la llenas, el pase imprime un código QR con esta liga.",
    )
    leyenda_pase = models.CharField(
        "leyenda al pie del pase", max_length=200, blank=True,
        default="Solicite su factura dentro del mes en curso.",
    )
    inicio_turno_1 = models.TimeField("inicio del turno 1", default=datetime.time(7, 0))
    inicio_turno_2 = models.TimeField("inicio del turno 2", default=datetime.time(15, 0))
    inicio_turno_3 = models.TimeField(
        "inicio del turno 3", null=True, blank=True,
        help_text="Déjalo vacío si solo hay dos turnos.",
    )
    descuento_maximo_caja = models.DecimalField(
        "descuento máximo sin autorización (%)", max_digits=5, decimal_places=2,
        default=Decimal("20"),
        help_text="Arriba de este porcentaje solo Cierre y facturación o Administración pueden aplicar descuento.",
    )

    class Meta:
        verbose_name = "configuración del hospital"
        verbose_name_plural = "configuración del hospital"

    def __str__(self):
        return "Configuración del hospital"

    @property
    def liga_qr_facturacion(self) -> str:
        """Liga del QR del pase: la configurada o, si no hay, el WhatsApp de facturación."""
        if self.url_facturacion:
            return self.url_facturacion
        digitos = "".join(c for c in self.whatsapp_facturacion if c.isdigit())[-10:]
        return f"https://wa.me/52{digitos}" if len(digitos) == 10 else ""

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("La configuración no se puede borrar.")

    @classmethod
    def obtener(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Contador(models.Model):
    """Consecutivos del sistema (folio de pases). Se incrementan dentro de una transacción."""

    FOLIO_PASE = "folio_pase"

    nombre = models.CharField(max_length=40, unique=True)
    siguiente = models.PositiveBigIntegerField(
        "siguiente número", default=1,
        help_text="El próximo pase cobrado llevará este folio.",
    )

    class Meta:
        verbose_name = "consecutivo"
        verbose_name_plural = "consecutivos (folios)"

    def __str__(self):
        return f"{self.nombre}: {self.siguiente}"

    def clean(self):
        if self.nombre == self.FOLIO_PASE:
            from operacion.models import Pase

            maximo = Pase.objects.aggregate(m=models.Max("folio"))["m"] or 0
            if self.siguiente <= maximo:
                raise ValidationError(
                    {"siguiente": f"Debe ser mayor que el último folio usado ({maximo})."}
                )


def siguiente_folio() -> int:
    """Reserva y devuelve el siguiente folio de pase.

    Debe llamarse dentro de una transacción (la del cobro). El UPDATE toma el
    candado de escritura, así que dos cajas nunca reciben el mismo número; si la
    transacción se revierte, el número no se consume.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("siguiente_folio() debe usarse dentro de transaction.atomic().")
    Contador.objects.get_or_create(nombre=Contador.FOLIO_PASE)
    Contador.objects.filter(nombre=Contador.FOLIO_PASE).update(siguiente=F("siguiente") + 1)
    return Contador.objects.get(nombre=Contador.FOLIO_PASE).siguiente - 1


def turno_actual(momento: datetime.datetime | None = None) -> int:
    """Devuelve 1, 2 o 3 según la hora local y los horarios configurados."""
    momento = timezone.localtime(momento) if momento else timezone.localtime()
    config = ConfiguracionHospital.obtener()
    hora = momento.time()
    t1, t2, t3 = config.inicio_turno_1, config.inicio_turno_2, config.inicio_turno_3
    if t3 is None:
        return 1 if t1 <= hora < t2 else 2
    if t1 <= hora < t2:
        return 1
    if t2 <= hora < t3:
        return 2
    return 3


def fecha_operativa(momento: datetime.datetime | None = None) -> datetime.date:
    """Fecha del turno: lo cobrado de madrugada en el turno nocturno cuenta para el día anterior."""
    momento = timezone.localtime(momento) if momento else timezone.localtime()
    config = ConfiguracionHospital.obtener()
    if momento.time() < config.inicio_turno_1:
        return momento.date() - datetime.timedelta(days=1)
    return momento.date()


def quincena_de(fecha: datetime.date) -> str:
    return "QNA-1" if fecha.day <= 15 else "QNA-2"


MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGOS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def mes_corto(fecha: datetime.date) -> str:
    """Formato del concentrado: ene-26."""
    return f"{MESES_CORTOS[fecha.month - 1]}-{fecha:%y}"
