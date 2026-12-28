"""Datos y utilidades compartidas por las pruebas (python manage.py test)."""

import datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase

from catalogos.models import Contador, Empresa, Especialidad, Estudio, Medico, fecha_operativa, turno_actual
from cuentas import roles
from cuentas.models import Perfil
from operacion import servicios
from operacion.models import Pago
from pacientes.models import Paciente

MX = ZoneInfo("America/Mexico_City")
# Martes 15 de diciembre de 2026, 10:00 en la Ciudad de México: turno 1.
MOMENTO = datetime.datetime(2026, 12, 15, 10, 0, tzinfo=MX)
CONTRASENA = "Prueba-Efrata-2026"


def usuario(nombre: str, rol: str | None, clave: str, **extra) -> User:
    u = User.objects.create_user(nombre, password=CONTRASENA, first_name=nombre.title(), **extra)
    Perfil.objects.update_or_create(usuario=u, defaults={"clave": clave})
    if rol:
        u.groups.add(Group.objects.get(name=rol))
    return User.objects.get(pk=u.pk)  # sin caché de permisos


class BaseEfrata(TestCase):
    """Usuarios de cada rol, catálogo mínimo y la hora fija en MOMENTO."""

    @classmethod
    def setUpTestData(cls):
        roles.sincronizar_roles()
        cls.recepcion = usuario("recepcion", roles.RECEPCION, "LRO")
        cls.caja = usuario("caja", roles.CAJA, "SVL")
        cls.cierre = usuario("cierre", roles.CIERRE, "CRD")
        cls.contabilidad = usuario("contabilidad", roles.CONTABILIDAD, "JPL")
        cls.admin = usuario("admin", roles.ADMINISTRACION, "ADM")
        cls.sin_rol = usuario("nadie", None, "NAD")

        cls.rayos, _ = Especialidad.objects.get_or_create(nombre="RAYOS X")
        cls.lab, _ = Especialidad.objects.get_or_create(nombre="LABORATORIO")
        cls.medico = Medico.objects.create(clave="RSAL", nombre="DR. RICARDO SALAS")
        cls.tele = Estudio.objects.create(
            nombre="TELE DE TORAX", especialidad=cls.rayos, precio=Decimal("450"),
            honorario_medico=Decimal("150"), medico_sugerido=cls.medico,
        )
        cls.bh = Estudio.objects.create(nombre="BIOMETRIA HEMATICA", especialidad=cls.lab, precio=Decimal("180"))
        cls.paciente = Paciente.objects.create(
            nombre="MARIA GUADALUPE", apellido_paterno="SANCHEZ", apellido_materno="PEREZ",
            telefono="5500000101", municipio="CUAUTITLAN", acepta_aviso_privacidad=True,
            empresa=Empresa.particular(),
        )
        Contador.objects.update_or_create(nombre=Contador.FOLIO_PASE, defaults={"siguiente": 5001})

    def setUp(self):
        cache.clear()  # bloqueos de inicio de sesión de otras pruebas
        self.reloj = mock.patch("django.utils.timezone.now", return_value=MOMENTO)
        self.reloj.start()
        self.addCleanup(self.reloj.stop)

    # --- atajos ---------------------------------------------------------
    @property
    def fecha(self):
        return fecha_operativa(MOMENTO)

    @property
    def turno(self):
        return turno_actual(MOMENTO)

    def registrar(self, estudios=None, conceptos_libres=None, especialidad=None, paciente=None):
        especialidad = especialidad or self.rayos
        estudios = [self.tele.pk] if estudios is None else estudios
        return servicios.crear_registro(
            recepcionista=self.recepcion,
            paciente=paciente or self.paciente,
            servicios=[{
                "especialidad_id": especialidad.pk,
                "estudios": estudios,
                "conceptos_libres": conceptos_libres or [],
            }],
        )

    def linea(self, pase, monto=None, metodo=Pago.EFECTIVO, **extra):
        """Una línea de cobro que paga `monto` (por omisión, el total del pase)."""
        monto = pase.total if monto is None else Decimal(str(monto))
        return servicios.LineaCobro(pase_id=pase.pk, pagos=[(metodo, monto, "")], **extra)

    def cobrar_todo(self, registro, cajero=None, metodo=Pago.EFECTIVO):
        lineas = [self.linea(p, metodo=metodo) for p in registro.pases.all()]
        return servicios.cobrar(registro_id=registro.pk, cajero=cajero or self.caja, lineas=lineas)
