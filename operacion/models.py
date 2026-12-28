from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum

from catalogos.models import Empresa, Especialidad, Estudio, Medico, Recomendacion
from pacientes.models import Paciente

CERO = Decimal("0.00")


def redondear(valor) -> Decimal:
    return Decimal(valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Registro(models.Model):
    """Visita que registra recepción. Caja la ve en tiempo real y la cobra."""

    PENDIENTE = "PENDIENTE"
    PARCIAL = "PARCIAL"
    COBRADO = "COBRADO"
    CANCELADO = "CANCELADO"
    ESTADOS = [
        (PENDIENTE, "Pendiente de cobro"),
        (PARCIAL, "Con saldo pendiente"),
        (COBRADO, "Cobrado"),
        (CANCELADO, "Cancelado"),
    ]

    paciente = models.ForeignKey(Paciente, on_delete=models.PROTECT, related_name="registros")
    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, related_name="+")
    titular = models.CharField(max_length=150, blank=True)
    recomendacion = models.ForeignKey(
        Recomendacion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    recepcionista = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="registros_recepcion",
    )
    turno = models.PositiveSmallIntegerField()
    fecha = models.DateField(db_index=True)
    creado = models.DateTimeField(auto_now_add=True, db_index=True)
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE, db_index=True)
    observaciones = models.TextField(blank=True)

    cancelado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    cancelado_en = models.DateTimeField(null=True, blank=True)
    motivo_cancelacion = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "registro de recepción"
        verbose_name_plural = "registros de recepción"
        permissions = [
            ("registrar_paciente", "Puede registrar pacientes y servicios (recepción)"),
            ("cobrar", "Puede cobrar e imprimir pases (caja)"),
            ("cancelar_servicio", "Puede cancelar servicios ya cobrados"),
            ("realizar_cierre", "Puede hacer el corte y cierre de caja"),
            ("capturar_factura", "Puede capturar facturas"),
            ("ver_concentrado", "Puede ver y exportar el concentrado"),
            ("gestionar_honorarios", "Puede registrar pagos a médicos"),
        ]

    def __str__(self):
        return f"{self.numero} · {self.paciente.nombre_completo}"

    @property
    def numero(self) -> str:
        return f"R-{self.pk:05d}" if self.pk else "R-nuevo"

    def pases_vigentes(self):
        return self.pases.exclude(estado=Pase.CANCELADO)

    @property
    def total(self) -> Decimal:
        return redondear(self.pases_vigentes().aggregate(t=Sum("total"))["t"] or CERO)

    @property
    def pagado(self) -> Decimal:
        return redondear(self.pases_vigentes().aggregate(t=Sum("pagado"))["t"] or CERO)

    @property
    def saldo(self) -> Decimal:
        return self.total - self.pagado

    def actualizar_estado(self, guardar: bool = True):
        estados = list(self.pases.values_list("estado", flat=True))
        vigentes = [e for e in estados if e != Pase.CANCELADO]
        if not vigentes:
            nuevo = self.CANCELADO
        elif all(e == Pase.PENDIENTE for e in vigentes):
            nuevo = self.PENDIENTE
        elif any(e in (Pase.PENDIENTE, Pase.PARCIAL) for e in vigentes):
            nuevo = self.PARCIAL
        else:
            nuevo = self.COBRADO
        if nuevo != self.estado:
            self.estado = nuevo
            if guardar:
                self.save(update_fields=["estado"])
        return nuevo


class Pase(models.Model):
    """Pase de servicio: una línea del concentrado con su propio folio.

    Recepción lo crea sin folio; el folio se asigna automáticamente cuando caja
    cobra. Un pase va a un área y a un médico y puede incluir varios estudios.
    """

    PENDIENTE = "PENDIENTE"
    PARCIAL = "PARCIAL"
    PAGADO = "PAGADO"
    CANCELADO = "CANCELADO"
    ESTADOS = [
        (PENDIENTE, "Pendiente de cobro"),
        (PARCIAL, "Anticipo (saldo pendiente)"),
        (PAGADO, "Pagado"),
        (CANCELADO, "Cancelado"),
    ]

    # Honorario del médico. Los colores siguen la convención de la base actual.
    H_NO_APLICA = "NO_APLICA"
    H_DIRECTO = "DIRECTO"      # azul turquesa: el paciente pagó directo al médico
    H_POR_PAGAR = "POR_PAGAR"  # azul claro: el dinero entró al hospital y el hospital paga al médico
    H_PAGADO = "PAGADO"        # verde: ya se le pagó al médico
    HONORARIO_ESTADOS = [
        (H_NO_APLICA, "Sin honorario"),
        (H_DIRECTO, "Pagó directo al médico"),
        (H_POR_PAGAR, "Por pagar al médico"),
        (H_PAGADO, "Pagado al médico"),
    ]
    FORMAS_PAGO_MEDICO = [("B", "Banco / transferencia"), ("C", "Efectivo de caja"), ("CHQ", "Cheque")]

    registro = models.ForeignKey(Registro, on_delete=models.CASCADE, related_name="pases")
    orden = models.PositiveSmallIntegerField(default=0)
    folio = models.PositiveBigIntegerField(unique=True, null=True, blank=True)

    especialidad = models.ForeignKey(Especialidad, on_delete=models.PROTECT, related_name="+")
    medico = models.ForeignKey(Medico, null=True, blank=True, on_delete=models.PROTECT, related_name="pases")
    concepto = models.CharField(max_length=300)
    precio_manual = models.BooleanField(
        default=False, help_text="Incluye un concepto que no está en el catálogo (precio capturado a mano).",
    )

    costo = models.DecimalField(max_digits=10, decimal_places=2)
    descuento_pct = models.DecimalField("descuento %", max_digits=5, decimal_places=2, default=CERO)
    motivo_descuento = models.CharField(max_length=150, blank=True)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    pagado = models.DecimalField(max_digits=10, decimal_places=2, default=CERO)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE, db_index=True)
    autorizacion = models.CharField(
        "autorización de aseguradora", max_length=60, blank=True,
    )

    paga_directo_medico = models.BooleanField("paga directo al médico", default=False)
    honorario = models.DecimalField(max_digits=10, decimal_places=2, default=CERO)
    honorario_estado = models.CharField(
        max_length=10, choices=HONORARIO_ESTADOS, default=H_NO_APLICA, db_index=True,
    )
    honorario_fecha_pago = models.DateField(null=True, blank=True)
    honorario_semana = models.CharField(max_length=10, blank=True)
    honorario_forma = models.CharField(max_length=3, choices=FORMAS_PAGO_MEDICO, blank=True)
    honorario_referencia = models.CharField(max_length=60, blank=True)
    honorario_recibo = models.CharField("recibo de honorarios", max_length=60, blank=True)
    honorario_pagado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )

    costo_externo = models.DecimalField("costo de maquila", max_digits=10, decimal_places=2, default=CERO)
    proveedor_externo = models.ForeignKey(
        Medico, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )

    cajero = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="pases_cobrados",
    )
    cobrado_en = models.DateTimeField(null=True, blank=True)
    fecha_cobro = models.DateField(null=True, blank=True, db_index=True)
    turno_cobro = models.PositiveSmallIntegerField(null=True, blank=True)
    impresiones = models.PositiveSmallIntegerField(default=0)
    factura = models.ForeignKey(
        "Factura", null=True, blank=True, on_delete=models.SET_NULL, related_name="pases",
    )

    cancelado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    cancelado_en = models.DateTimeField(null=True, blank=True)
    motivo_cancelacion = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["registro_id", "orden", "id"]
        verbose_name = "pase de servicio"
        verbose_name_plural = "pases de servicio"
        constraints = [
            models.CheckConstraint(
                condition=Q(descuento_pct__gte=0) & Q(descuento_pct__lte=100), name="pase_descuento_valido",
            ),
            models.CheckConstraint(condition=Q(pagado__lte=models.F("total")), name="pase_no_pagar_de_mas"),
        ]

    def __str__(self):
        folio = self.folio or "sin folio"
        return f"Pase {folio} · {self.concepto}"

    @property
    def saldo(self) -> Decimal:
        return self.total - self.pagado

    def calcular_total(self) -> Decimal:
        """Lo que cobra caja: costo menos descuento y, si el paciente le paga su
        honorario directo al médico, menos ese honorario (ese dinero no entra al hospital)."""
        bruto = redondear(self.costo * (Decimal("100") - self.descuento_pct) / Decimal("100"))
        if self.paga_directo_medico:
            bruto = max(bruto - self.honorario, CERO)
        self.total = redondear(bruto)
        return self.total

    @property
    def color_honorario(self) -> str:
        return {
            self.H_DIRECTO: "turquesa",
            self.H_POR_PAGAR: "azul",
            self.H_PAGADO: "verde",
        }.get(self.honorario_estado, "")

    @property
    def clave_modalidad(self) -> str:
        """Columna de la base actual: PP (paciente pagó al médico), B, C o CHQ."""
        if self.honorario_estado == self.H_DIRECTO:
            return "PP"
        if self.honorario_estado == self.H_PAGADO:
            return self.honorario_forma
        return ""

    def montos_por_metodo(self) -> dict[str, Decimal]:
        montos = {m: CERO for m, _ in Pago.METODOS}
        for pago in self.pagos.all():
            if not pago.cancelado:
                montos[pago.metodo] += pago.monto
        return montos


class ConceptoPase(models.Model):
    """Cada estudio dentro de un pase, con el precio del catálogo al momento del registro."""

    pase = models.ForeignKey(Pase, on_delete=models.CASCADE, related_name="conceptos")
    estudio = models.ForeignKey(Estudio, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    descripcion = models.CharField(max_length=200)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    honorario = models.DecimalField(max_digits=10, decimal_places=2, default=CERO)
    costo_externo = models.DecimalField(max_digits=10, decimal_places=2, default=CERO)

    class Meta:
        verbose_name = "estudio del pase"
        verbose_name_plural = "estudios del pase"

    def __str__(self):
        return self.descripcion


class CorteCaja(models.Model):
    """Corte de un turno. Solo quien tiene permiso de cierre puede cerrarlo."""

    fecha = models.DateField(db_index=True)
    turno = models.PositiveSmallIntegerField()
    realizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)
    fondo_inicial = models.DecimalField(max_digits=10, decimal_places=2, default=CERO)
    total_efectivo = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    total_debito = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    total_credito = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    total_transferencia = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    total_aseguradora = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    total_salidas = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    efectivo_esperado = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    efectivo_contado = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    diferencia = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    numero_pagos = models.PositiveIntegerField(default=0)
    observaciones = models.TextField(blank=True)

    class Meta:
        ordering = ["-fecha", "-turno", "-creado"]
        verbose_name = "corte de caja"
        verbose_name_plural = "cortes de caja"

    def __str__(self):
        return f"Corte {self.fecha:%d/%m/%Y} turno {self.turno}"

    @property
    def total_tarjeta(self) -> Decimal:
        return self.total_debito + self.total_credito


class Pago(models.Model):
    """Dinero recibido por un pase. El corte suma estos movimientos."""

    EFECTIVO = "EFECTIVO"
    DEBITO = "DEBITO"
    CREDITO = "CREDITO"
    TRANSFERENCIA = "TRANSFERENCIA"
    ASEGURADORA = "ASEGURADORA"
    METODOS = [
        (EFECTIVO, "Efectivo"),
        (DEBITO, "Tarjeta de débito"),
        (CREDITO, "Tarjeta de crédito"),
        (TRANSFERENCIA, "Transferencia"),
        (ASEGURADORA, "Aseguradora / empresa (crédito)"),
    ]

    pase = models.ForeignKey(Pase, on_delete=models.PROTECT, related_name="pagos")
    metodo = models.CharField(max_length=14, choices=METODOS)
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    referencia = models.CharField(
        max_length=60, blank=True, help_text="Autorización de la terminal o folio de la transferencia.",
    )
    cajero = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pagos")
    fecha = models.DateField(db_index=True)
    turno = models.PositiveSmallIntegerField()
    creado = models.DateTimeField(auto_now_add=True)
    corte = models.ForeignKey(CorteCaja, null=True, blank=True, on_delete=models.PROTECT, related_name="pagos")
    cancelado = models.BooleanField(default=False)

    class Meta:
        ordering = ["creado"]
        verbose_name = "pago"
        verbose_name_plural = "pagos"
        constraints = [models.CheckConstraint(condition=Q(monto__gt=0), name="pago_monto_positivo")]

    def __str__(self):
        return f"{self.get_metodo_display()} {self.monto}"


class MovimientoCaja(models.Model):
    """Salida de efectivo de caja (p. ej. honorarios pagados en efectivo). Resta en el corte."""

    pase = models.ForeignKey(Pase, null=True, blank=True, on_delete=models.PROTECT, related_name="salidas")
    concepto = models.CharField(max_length=200)
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    fecha = models.DateField(db_index=True)
    turno = models.PositiveSmallIntegerField()
    creado = models.DateTimeField(auto_now_add=True)
    corte = models.ForeignKey(CorteCaja, null=True, blank=True, on_delete=models.PROTECT, related_name="salidas")

    class Meta:
        ordering = ["creado"]
        verbose_name = "salida de caja"
        verbose_name_plural = "salidas de caja"
        constraints = [models.CheckConstraint(condition=Q(monto__gt=0), name="salida_monto_positivo")]

    def __str__(self):
        return f"{self.concepto} {self.monto}"


class Factura(models.Model):
    """Factura capturada para uno o varios pases. Se emite en el sistema de facturación del hospital."""

    SOLICITADA = "SOLICITADA"
    EMITIDA = "EMITIDA"
    CANCELADA = "CANCELADA"
    ESTADOS = [(SOLICITADA, "Solicitada"), (EMITIDA, "Emitida"), (CANCELADA, "Cancelada")]

    USOS_CFDI = [
        ("D01", "D01 · Honorarios médicos, dentales y gastos hospitalarios"),
        ("G03", "G03 · Gastos en general"),
        ("G01", "G01 · Adquisición de mercancías"),
        ("S01", "S01 · Sin efectos fiscales"),
        ("CP01", "CP01 · Pagos"),
    ]
    REGIMENES = [
        ("605", "605 · Sueldos y salarios"),
        ("612", "612 · Personas físicas con actividades empresariales"),
        ("626", "626 · Régimen simplificado de confianza"),
        ("616", "616 · Sin obligaciones fiscales"),
        ("601", "601 · General de ley personas morales"),
        ("603", "603 · Personas morales con fines no lucrativos"),
        ("621", "621 · Incorporación fiscal"),
        ("625", "625 · Plataformas tecnológicas"),
    ]

    serie = models.CharField(max_length=5, default="B")
    numero = models.CharField("número", max_length=20, blank=True)
    fecha = models.DateField(null=True, blank=True)
    rfc = models.CharField("RFC", max_length=13)
    razon_social = models.CharField("nombre o razón social", max_length=200)
    regimen_fiscal = models.CharField(max_length=3, choices=REGIMENES, default="605")
    uso_cfdi = models.CharField("uso del CFDI", max_length=4, choices=USOS_CFDI, default="D01")
    codigo_postal = models.CharField("C.P. fiscal", max_length=5)
    email = models.EmailField("correo para enviar la factura", blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    estado = models.CharField(max_length=10, choices=ESTADOS, default=SOLICITADA, db_index=True)
    notas = models.TextField(blank=True)
    capturada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "factura"
        verbose_name_plural = "facturas"
        constraints = [
            models.UniqueConstraint(
                fields=["serie", "numero"], condition=~Q(numero=""), name="factura_serie_numero_unico",
            ),
        ]

    def __str__(self):
        return f"{self.serie}-{self.numero}" if self.numero else f"Solicitud {self.pk} · {self.rfc}"
