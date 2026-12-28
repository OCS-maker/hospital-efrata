"""
Datos de demostración: usuarios por rol, catálogo, pacientes ficticios y
movimientos de ayer y de hoy para probar el sistema completo.

    python manage.py datos_demo

Todos los nombres, teléfonos y precios son inventados.
"""

import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from catalogos.models import (
    Contador, Empresa, Especialidad, Estudio, Medico, Recomendacion, fecha_operativa, turno_actual,
)
from cuentas import roles
from operacion import servicios
from operacion.models import Pago, Pase, Registro
from pacientes.models import Paciente

CONTRASENA_DEMO = "Efrata-Demo-2026"

USUARIOS = [
    # usuario, nombre, apellidos, clave, rol
    ("recepcion", "Lucía", "Ramírez Ortega", "LRO", roles.RECEPCION),
    ("recepcion2", "Martha", "Gómez Soto", "MGS", roles.RECEPCION),
    ("caja", "Sofía", "Vargas León", "SVL", roles.CAJA),
    ("cierre", "Elena", "Ruiz Díaz", "ERD", roles.CIERRE),
    ("contabilidad", "Jorge", "Pérez Luna", "JPL", roles.CONTABILIDAD),
    ("admin", "Administración", "Sistema", "ADM", roles.ADMINISTRACION),
]

MEDICOS = [
    # clave, nombre, especialidades
    ("AMEN", "DR. ALBERTO MÉNDEZ RUIZ", ["MEDICINA GENERAL", "URGENCIAS"]),
    ("LTOR", "DRA. LAURA TORRES VEGA", ["PEDIATRÍA"]),
    ("RSAL", "DR. RICARDO SALAS IBARRA", ["RAYOS X", "ULTRASONIDO"]),
    ("PNAV", "DRA. PATRICIA NAVARRO GIL", ["ULTRASONIDO", "COLONOSCOPIA"]),
    ("ECAS", "DR. EDUARDO CASTILLO MORA", ["ELECTROCARDIOGRAMA"]),
]

AYUNO = "Ayuno de 8 a 12 horas. Puede tomar agua."
ESTUDIOS = [
    # área, nombre, precio, honorario, médico sugerido, maquila, preparación, entrega
    ("LABORATORIO", "BIOMETRÍA HEMÁTICA", 180, 0, None, 0, "", "El mismo día"),
    ("LABORATORIO", "QUÍMICA SANGUÍNEA DE 6 ELEMENTOS", 350, 0, None, 0, AYUNO, "El mismo día"),
    ("LABORATORIO", "EXAMEN GENERAL DE ORINA", 120, 0, None, 0, "Primera orina de la mañana en frasco estéril.", "El mismo día"),
    ("LABORATORIO", "PERFIL DE LÍPIDOS", 380, 0, None, 0, AYUNO, "El mismo día"),
    ("LABORATORIO", "HEMOGLOBINA GLUCOSILADA", 320, 0, None, 0, "", "Al día siguiente"),
    ("LABORATORIO", "PRUEBA DE EMBARAZO EN SANGRE", 250, 0, None, 0, "", "El mismo día"),
    ("LABORATORIO", "PERFIL TIROIDEO", 650, 0, None, 380, "", "3 días hábiles"),
    ("LABORATORIO", "GRUPO SANGUÍNEO Y RH", 150, 0, None, 0, "", "El mismo día"),
    ("RAYOS X", "TELE DE TÓRAX", 450, 150, "RSAL", 0, "Sin objetos metálicos.", "1 hora"),
    ("RAYOS X", "COLUMNA LUMBAR AP Y LATERAL", 650, 200, "RSAL", 0, "Sin objetos metálicos.", "1 hora"),
    ("RAYOS X", "RODILLA DOS PROYECCIONES", 500, 170, "RSAL", 0, "", "1 hora"),
    ("RAYOS X", "MANO DOS PROYECCIONES", 400, 130, "RSAL", 0, "", "1 hora"),
    ("ULTRASONIDO", "ULTRASONIDO ABDOMINAL SUPERIOR", 900, 400, "RSAL", 0, "Ayuno de 6 horas.", "El mismo día"),
    ("ULTRASONIDO", "ULTRASONIDO PÉLVICO", 850, 380, "RSAL", 0, "Vejiga llena: tomar 1 litro de agua una hora antes.", "El mismo día"),
    ("ULTRASONIDO", "ULTRASONIDO OBSTÉTRICO", 900, 400, "PNAV", 0, "", "El mismo día"),
    ("ULTRASONIDO", "ULTRASONIDO MAMARIO", 1100, 500, "PNAV", 0, "Sin desodorante ni cremas.", "El mismo día"),
    ("ELECTROCARDIOGRAMA", "ELECTROCARDIOGRAMA EN REPOSO", 350, 150, "ECAS", 0, "", "El mismo día"),
    ("MEDICINA GENERAL", "CONSULTA DE MEDICINA GENERAL", 350, 200, "AMEN", 0, "", ""),
    ("PEDIATRÍA", "CONSULTA DE PEDIATRÍA", 550, 350, "LTOR", 0, "", ""),
    ("URGENCIAS", "CONSULTA DE URGENCIAS", 650, 350, "AMEN", 0, "", ""),
    ("URGENCIAS", "CURACIÓN MENOR", 300, 0, None, 0, "", ""),
    ("URGENCIAS", "APLICACIÓN DE INYECCIÓN", 80, 0, None, 0, "", ""),
    ("ENFERMERÍA", "TOMA DE SIGNOS VITALES", 50, 0, None, 0, "", ""),
    ("ENFERMERÍA", "APLICACIÓN DE SUERO", 450, 0, None, 0, "", ""),
    ("COLONOSCOPIA", "COLONOSCOPIA DIAGNÓSTICA", 4500, 2000, "PNAV", 0, "Dieta líquida y preparación intestinal el día anterior. Pida sus indicaciones por escrito.", "El mismo día"),
    ("HOSPITALIZACIÓN", "DÍA DE HOSPITALIZACIÓN (HABITACIÓN ESTÁNDAR)", 2800, 0, None, 0, "", ""),
]

PACIENTES = [
    # nombre, paterno, materno, nacimiento, sexo, teléfono, municipio, recomendación, tutor
    ("MARÍA GUADALUPE", "SÁNCHEZ", "PÉREZ", "1985-03-14", "M", "5500000101", "CUAUTITLÁN", "YA HABÍA VENIDO", ""),
    ("MA. GUADALUPE", "SANCHES", "PEREZ", "1985-03-14", "M", "5500000101", "CUAUTITLÁN", "PASANDO", ""),
    ("JOSÉ LUIS", "HERNÁNDEZ", "LÓPEZ", "1972-11-02", "H", "5500000102", "CUAUTITLÁN IZCALLI", "FACEBOOK", ""),
    ("ANA SOFÍA", "GONZÁLEZ", "RAMÍREZ", "2016-06-20", "M", "5500000103", "TULTITLÁN", "YA HABÍA VENIDO", "RAMÍREZ CRUZ VERÓNICA"),
    ("JUAN CARLOS", "MARTÍNEZ", "FLORES", "1990-01-09", "H", "5500000104", "CUAUTITLÁN", "GOOGLE / INTERNET", ""),
    ("ROSA ELENA", "VELÁZQUEZ", "MORALES", "1958-08-30", "M", "5500000105", "TEOLOYUCAN", "RECOMENDACIÓN DE MÉDICO", ""),
    ("ROSA HELENA", "BELASQUEZ", "MORALES", "1958-08-30", "M", "", "TEOLOYUCAN", "", ""),
    ("MIGUEL ÁNGEL", "TORRES", "JIMÉNEZ", "1981-04-17", "H", "5500000106", "MELCHOR OCAMPO", "PASANDO", ""),
    ("XIMENA", "CRUZ", "ÁVILA", "2019-12-05", "M", "5500000107", "CUAUTITLÁN", "RECOMENDACIÓN DE FAMILIAR O CONOCIDO", "ÁVILA SOTO KARLA"),
    ("FRANCISCO JAVIER", "REYES", "DOMÍNGUEZ", "1966-02-11", "H", "5500000108", "ZUMPANGO", "YA HABÍA VENIDO", ""),
    ("PATRICIA", "MORENO", "CASTRO", "1994-07-23", "M", "5500000109", "CUAUTITLÁN IZCALLI", "FACEBOOK", ""),
    ("ALEJANDRO", "RUIZ", "MENDOZA", "1988-10-01", "H", "5500000110", "TULTEPEC", "GOOGLE / INTERNET", ""),
    ("YESENIA", "ORTIZ", "GUTIÉRREZ", "1999-05-28", "M", "5500000111", "CUAUTITLÁN", "PASANDO", ""),
    ("ROBERTO", "AGUILAR", "NÚÑEZ", "1950-09-19", "H", "5500000112", "TEOLOYUCAN", "YA HABÍA VENIDO", ""),
    ("DIANA LAURA", "MEDINA", "ROJAS", "2002-03-03", "M", "5500000113", "CUAUTITLÁN", "FACEBOOK", ""),
    ("SERGIO", "CHÁVEZ", "LUNA", "1977-12-12", "H", "5500000114", "CUAUTITLÁN IZCALLI", "RECOMENDACIÓN DE MÉDICO", ""),
]


class Command(BaseCommand):
    help = "Crea usuarios de prueba, catálogo y movimientos ficticios para conocer el sistema."

    def add_arguments(self, parser):
        parser.add_argument(
            "--en-produccion", action="store_true",
            help="Permite correrlo con DEBUG=False (solo para un servidor de pruebas).",
        )

    def handle(self, *args, **opciones):
        if not settings.DEBUG and not opciones["en_produccion"]:
            raise CommandError(
                "DEBUG está apagado. Los datos de demostración no deben cargarse en el sistema real. "
                "Si es un servidor de pruebas, usa --en-produccion."
            )
        if Registro.objects.exists() or Paciente.objects.exists():
            raise CommandError(
                "La base ya tiene pacientes o registros. Usa una base vacía: borra datos/efrata.sqlite3 "
                "y corre «python manage.py migrate» antes de cargar la demostración."
            )
        with transaction.atomic():
            usuarios = self._usuarios()
            self._catalogo()
            pacientes = self._pacientes(usuarios["recepcion"])
            self._movimientos(usuarios, pacientes)

        self.stdout.write(self.style.SUCCESS("Datos de demostración listos."))
        self.stdout.write(f"Contraseña de todos los usuarios de prueba: {CONTRASENA_DEMO}")
        for usuario, nombre, apellidos, clave, rol in USUARIOS:
            self.stdout.write(f"  {usuario:<13} {rol:<24} {nombre} {apellidos} ({clave})")
        self.stdout.write(self.style.WARNING("Cambia estas contraseñas o borra estos usuarios antes de usar el sistema real."))

    # ------------------------------------------------------------------
    def _usuarios(self):
        User = get_user_model()
        creados = {}
        for usuario, nombre, apellidos, clave, rol in USUARIOS:
            u, _ = User.objects.get_or_create(username=usuario)
            u.first_name, u.last_name = nombre, apellidos
            u.is_staff = rol == roles.ADMINISTRACION
            u.is_superuser = rol == roles.ADMINISTRACION
            u.set_password(CONTRASENA_DEMO)
            u.save()
            u.groups.set([Group.objects.get(name=rol)])
            u.perfil.clave = clave
            u.perfil.save()
            creados[usuario] = User.objects.get(pk=u.pk)  # recarga sin caché de permisos
        return creados

    def _catalogo(self):
        areas = {e.nombre: e for e in Especialidad.objects.all()}
        medicos = {}
        for clave, nombre, especialidades in MEDICOS:
            m, _ = Medico.objects.update_or_create(clave=clave, defaults={"nombre": nombre})
            m.especialidades.set([areas[e] for e in especialidades])
            medicos[clave] = m
        externo, _ = Medico.objects.update_or_create(
            clave="LABREF", defaults={"nombre": "LABORATORIO DE REFERENCIA (DEMO)", "es_proveedor_externo": True},
        )
        for area, nombre, precio, honorario, sugerido, maquila, preparacion, entrega in ESTUDIOS:
            Estudio.objects.update_or_create(
                especialidad=areas[area], nombre=nombre,
                defaults={
                    "precio": Decimal(precio), "honorario_medico": Decimal(honorario),
                    "medico_sugerido": medicos.get(sugerido), "costo_externo": Decimal(maquila),
                    "proveedor_externo": externo if maquila else None,
                    "preparacion": preparacion, "tiempo_entrega": entrega,
                },
            )
        Empresa.objects.get_or_create(nombre="TRANSPORTES DEMO DEL VALLE", defaults={"tipo": "EMPRESA"})
        Empresa.objects.get_or_create(nombre="SEGUROS DEMO", defaults={"tipo": "ASEGURADORA"})
        # Folios con un número realista, como si ya se viniera usando.
        if not Pase.objects.filter(folio__isnull=False).exists():
            Contador.objects.filter(nombre=Contador.FOLIO_PASE).update(siguiente=4801)

    def _pacientes(self, recepcionista):
        recomendaciones = {r.nombre: r for r in Recomendacion.objects.all()}
        creados = []
        ahora = timezone.now()
        for nombre, paterno, materno, nacimiento, sexo, tel, municipio, recomendacion, tutor in PACIENTES:
            creados.append(Paciente.objects.create(
                nombre=nombre, apellido_paterno=paterno, apellido_materno=materno,
                fecha_nacimiento=datetime.date.fromisoformat(nacimiento), sexo=sexo,
                telefono=tel, municipio=municipio, recomendacion=recomendaciones.get(recomendacion),
                tutor=tutor, empresa=Empresa.particular(), titular="MISMO",
                acepta_aviso_privacidad=bool(tel), fecha_aviso_privacidad=ahora if tel else None,
                creado_por=recepcionista,
            ))
        return creados

    # ------------------------------------------------------------------
    def _servicio(self, area, *nombres, medico=None, libres=None):
        especialidad = Especialidad.objects.get(nombre=area)
        return {
            "especialidad_id": especialidad.pk,
            "medico_id": Medico.objects.get(clave=medico).pk if medico else None,
            "estudios": [Estudio.objects.get(especialidad=especialidad, nombre=n).pk for n in nombres],
            "conceptos_libres": libres or [],
        }

    def _registrar(self, recepcionista, paciente, *servicios_, momento=None, observaciones=""):
        registro = servicios.crear_registro(
            recepcionista=recepcionista, paciente=paciente, servicios=list(servicios_),
            observaciones=observaciones,
        )
        if momento:
            Registro.objects.filter(pk=registro.pk).update(
                creado=momento, fecha=fecha_operativa(momento), turno=turno_actual(momento),
            )
            registro.refresh_from_db()
        return registro

    def _cobrar(self, registro, cajero, metodo=Pago.EFECTIVO, momento=None, directo=False, descuento=0,
                anticipo=None):
        lineas = []
        for pase in registro.pases.all():
            total = (pase.costo * (Decimal(100) - Decimal(descuento)) / 100).quantize(Decimal("0.01"))
            if directo and pase.honorario > 0:
                total -= pase.honorario  # caja solo cobra la parte del hospital
            monto = Decimal(anticipo) if anticipo else total
            referencia = "" if metodo == Pago.EFECTIVO else f"DEMO{pase.pk:04d}"
            lineas.append(servicios.LineaCobro(
                pase_id=pase.pk, descuento_pct=Decimal(descuento),
                motivo_descuento="Convenio de demostración" if descuento else "",
                paga_directo_medico=directo and pase.honorario > 0, anticipo=bool(anticipo),
                pagos=[(metodo, monto, referencia)],
            ))
        pases = servicios.cobrar(registro_id=registro.pk, cajero=cajero, lineas=lineas)
        if momento:
            fecha, turno = fecha_operativa(momento), turno_actual(momento)
            ids = [p.pk for p in pases]
            Pase.objects.filter(pk__in=ids).update(cobrado_en=momento, fecha_cobro=fecha, turno_cobro=turno)
            Pago.objects.filter(pase_id__in=ids).update(fecha=fecha, turno=turno, creado=momento)
        Pase.objects.filter(pk__in=[p.pk for p in pases]).update(impresiones=1)
        return pases

    def _movimientos(self, u, p):
        recep, recep2, caja, cierre = u["recepcion"], u["recepcion2"], u["caja"], u["cierre"]
        zona = timezone.get_current_timezone()
        hoy = fecha_operativa()
        ayer = hoy - datetime.timedelta(days=1)

        def a_las(dia, hora, minuto=0):
            return datetime.datetime.combine(dia, datetime.time(hora, minuto), tzinfo=zona)

        # --- Ayer, turno 1 (ya con el corte cerrado) ---
        r = self._registrar(recep, p[0], self._servicio("LABORATORIO", "BIOMETRÍA HEMÁTICA", "QUÍMICA SANGUÍNEA DE 6 ELEMENTOS"), momento=a_las(ayer, 8, 5))
        self._cobrar(r, caja, momento=a_las(ayer, 8, 12))
        r = self._registrar(recep, p[2], self._servicio("RAYOS X", "TELE DE TÓRAX"), momento=a_las(ayer, 9, 30))
        self._cobrar(r, caja, metodo=Pago.DEBITO, momento=a_las(ayer, 9, 36))
        r = self._registrar(recep, p[5], self._servicio("ULTRASONIDO", "ULTRASONIDO ABDOMINAL SUPERIOR"), momento=a_las(ayer, 10, 15))
        self._cobrar(r, caja, momento=a_las(ayer, 10, 22), directo=True)
        r = self._registrar(recep, p[7], self._servicio("RAYOS X", "COLUMNA LUMBAR AP Y LATERAL"), momento=a_las(ayer, 11, 40))
        self._cobrar(r, cierre, metodo=Pago.TRANSFERENCIA, momento=a_las(ayer, 11, 47))
        r = self._registrar(recep, p[3], self._servicio("PEDIATRÍA", "CONSULTA DE PEDIATRÍA"), momento=a_las(ayer, 12, 10))
        self._cobrar(r, caja, momento=a_las(ayer, 12, 14))
        r = self._registrar(recep, p[9], self._servicio("ELECTROCARDIOGRAMA", "ELECTROCARDIOGRAMA EN REPOSO"),
                            self._servicio("LABORATORIO", "PERFIL DE LÍPIDOS"), momento=a_las(ayer, 13, 5))
        self._cobrar(r, caja, metodo=Pago.CREDITO, momento=a_las(ayer, 13, 15))
        servicios.cerrar_corte(fecha=ayer, turno=1, usuario=cierre, fondo_inicial="500",
                               efectivo_contado="2080", observaciones="Corte de demostración.")

        # --- Ayer, turno 2 (sin cerrar, para practicar el cierre) ---
        r = self._registrar(recep2, p[10], self._servicio("ULTRASONIDO", "ULTRASONIDO PÉLVICO"), momento=a_las(ayer, 16, 20))
        self._cobrar(r, caja, momento=a_las(ayer, 16, 31))
        r = self._registrar(recep2, p[11], self._servicio("URGENCIAS", "CONSULTA DE URGENCIAS", "APLICACIÓN DE INYECCIÓN"), momento=a_las(ayer, 19, 9))
        self._cobrar(r, caja, momento=a_las(ayer, 19, 18), descuento=10)

        # Honorarios ya pagados a Rayos X (verde) por banco.
        por_pagar = list(Pase.objects.filter(
            honorario_estado=Pase.H_POR_PAGAR, especialidad__nombre="RAYOS X", fecha_cobro=ayer,
        ).values_list("pk", flat=True))
        if por_pagar:
            servicios.pagar_honorarios(
                pase_ids=por_pagar, usuario=cierre, fecha_pago=hoy, semana=hoy.strftime("%V"),
                forma="B", referencia="SPEI DEMO 001", recibo="RH-DEMO-1",
            )

        # Una factura solicitada y una emitida.
        primeros = list(Pase.objects.filter(registro__paciente=p[2], folio__isnull=False))
        servicios.capturar_factura(pase_ids=[x.pk for x in primeros], usuario=cierre, datos={
            "rfc": "HELJ721102AB1", "razon_social": "JOSÉ LUIS HERNÁNDEZ LÓPEZ", "regimen_fiscal": "605",
            "uso_cfdi": "D01", "codigo_postal": "54800", "serie": "B", "numero": "1001",
        })
        lab = list(Pase.objects.filter(registro__paciente=p[0], folio__isnull=False))
        servicios.capturar_factura(pase_ids=[x.pk for x in lab], usuario=cierre, datos={
            "rfc": "SAPG850314XY2", "razon_social": "MARÍA GUADALUPE SÁNCHEZ PÉREZ", "regimen_fiscal": "605",
            "uso_cfdi": "D01", "codigo_postal": "54800", "email": "paciente.demo@example.com",
        })

        # --- Hoy: algunos ya cobrados (corte abierto) ---
        ahora = timezone.localtime()
        base = ahora - datetime.timedelta(hours=2)
        r = self._registrar(recep, p[12], self._servicio("LABORATORIO", "PRUEBA DE EMBARAZO EN SANGRE"), momento=base)
        self._cobrar(r, caja, momento=base + datetime.timedelta(minutes=6))
        r = self._registrar(recep, p[13], self._servicio("MEDICINA GENERAL", "CONSULTA DE MEDICINA GENERAL"),
                            momento=base + datetime.timedelta(minutes=25))
        self._cobrar(r, caja, momento=base + datetime.timedelta(minutes=31), directo=True)
        r = self._registrar(recep, p[15], self._servicio("COLONOSCOPIA", "COLONOSCOPIA DIAGNÓSTICA"),
                            momento=base + datetime.timedelta(minutes=50), observaciones="Trae su preparación.")
        self._cobrar(r, caja, metodo=Pago.DEBITO, momento=base + datetime.timedelta(minutes=58), anticipo="2000")

        # --- Hoy: pacientes esperando en caja ---
        self._registrar(recep, p[4], self._servicio("RAYOS X", "RODILLA DOS PROYECCIONES"),
                        self._servicio("LABORATORIO", "BIOMETRÍA HEMÁTICA", "EXAMEN GENERAL DE ORINA"),
                        momento=ahora - datetime.timedelta(minutes=18))
        self._registrar(recep, p[8], self._servicio("PEDIATRÍA", "CONSULTA DE PEDIATRÍA"),
                        momento=ahora - datetime.timedelta(minutes=7), observaciones="Viene con su mamá.")
        self._registrar(recep, p[14], self._servicio(
            "FARMACIA", libres=[{"descripcion": "Paracetamol 500 mg caja con 10", "precio": "45"}],
        ), momento=ahora - datetime.timedelta(minutes=2))
