import datetime
import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase
from openpyxl import Workbook

from efrata.pruebas import BaseEfrata
from operacion import servicios
from operacion.servicios import ErrorOperacion
from pacientes.busqueda import buscar, fusionar, posibles_duplicados
from pacientes.fonetica import clave_fonetica, limpiar_nombre
from pacientes.management.commands.importar_directorio import separar_nombre
from pacientes.models import Paciente


class FoneticaTests(SimpleTestCase):
    def test_faltas_de_ortografia_dan_la_misma_clave(self):
        pares = [
            ("SÁNCHEZ PÉREZ MARÍA", "SANCHES PERES MARIA"),
            ("VELÁZQUEZ", "BELASQUEZ"),
            ("HERNÁNDEZ", "ERNANDES"),
            ("RODRÍGUEZ", "RODRIGES"),
            ("GONZÁLEZ", "GONSALES"),
            ("XIMENA", "JIMENA"),
            ("YESENIA", "LLESENIA"),
            ("CERVANTES", "SERVANTES"),
            ("QUINTERO", "KINTERO"),
            ("GUTIÉRREZ", "GUTIERES"),
            ("MA. GUADALUPE", "MARIA GUADALUPE"),
        ]
        for a, b in pares:
            with self.subTest(a=a, b=b):
                self.assertEqual(clave_fonetica(a), clave_fonetica(b))

    def test_apellidos_distintos_no_se_confunden(self):
        self.assertNotEqual(clave_fonetica("PEREZ"), clave_fonetica("PERALTA"))
        self.assertNotEqual(clave_fonetica("LUNA"), clave_fonetica("LARA"))

    def test_nombres_en_mayusculas_sin_acentos_con_enie(self):
        self.assertEqual(limpiar_nombre("  josé   pérez  nuñez "), "JOSE PEREZ NUÑEZ")


class DuplicadosTests(BaseEfrata):
    def test_avisa_si_ya_existe_con_otra_ortografia(self):
        similares = posibles_duplicados(nombre="MA GUADALUPE", apellido_paterno="SANCHES", apellido_materno="PERES")
        self.assertEqual(similares[0]["id"], self.paciente.pk)
        self.assertEqual(similares[0]["nivel"], "alto")

    def test_fecha_de_nacimiento_distinta_baja_el_aviso(self):
        self.paciente.fecha_nacimiento = datetime.date(1985, 3, 14)
        self.paciente.save()
        similares = posibles_duplicados(nombre="MARIA GUADALUPE", apellido_paterno="SANCHEZ",
                                        apellido_materno="PEREZ", fecha_nacimiento=datetime.date(2001, 7, 2))
        self.assertEqual(similares[0]["nivel"], "medio")

    def test_busqueda_por_id_telefono_y_nombre_mal_escrito(self):
        for texto in (str(self.paciente.pk), "55 0000 0101", "sanches maria", "Sánchez Pérez"):
            with self.subTest(texto=texto):
                self.assertIn(self.paciente, buscar(texto))

    def test_fusionar_mueve_las_visitas_al_id_correcto(self):
        duplicado = Paciente.objects.create(nombre="MA GUADALUPE", apellido_paterno="SANCHES",
                                            telefono="5500000199", email="lupita@example.com")
        registro = self.registrar(paciente=duplicado)
        movidos = fusionar(self.paciente, duplicado, self.admin)
        self.assertEqual(movidos, 1)
        registro.refresh_from_db()
        duplicado.refresh_from_db()
        self.paciente.refresh_from_db()
        self.assertEqual(registro.paciente, self.paciente)
        self.assertFalse(duplicado.activo)
        self.assertEqual(duplicado.fusionado_en, self.paciente)
        self.assertEqual(self.paciente.email, "lupita@example.com", "completa los datos vacíos")
        # Buscar el ID viejo lleva al paciente correcto.
        self.assertEqual(buscar(str(duplicado.pk)), [self.paciente])
        with self.assertRaisesMessage(ErrorOperacion, "fusionó"):
            servicios.crear_registro(recepcionista=self.recepcion, paciente=duplicado, servicios=[
                {"especialidad_id": self.rayos.pk, "estudios": [self.tele.pk]},
            ])


class ImportarDirectorioTests(BaseEfrata):
    def crear_excel(self, carpeta):
        libro = Workbook()
        hoja = libro.active
        hoja.append(["ID", "PACIENTE", "EMPRESA", "TITULAR", "DIRECCIÓN", "TELÉFONOS", "EMAIL",
                     "FECHA DE NACIMIENTO", "SEXO"])
        hoja.append([1532, "RAMÍREZ LÓPEZ ANA SOFÍA", "PARTICULAR", "MISMO", "TULTITLÁN",
                     "55 0000 0301 / 55 0000 0302", "ana@example.com", datetime.datetime(1990, 5, 4), "MUJER"])
        hoja.append([1533, "DE LA CRUZ PÉREZ JUAN CARLOS", "TRANSPORTES DEMO", "", "Av. Juárez 15",
                     "5500000303", "", "04/05/1971", "H"])
        hoja.append([None, None, None, None, None, None, None, None, None])
        ruta = Path(carpeta) / "directorio.xlsx"
        libro.save(ruta)
        return ruta

    def importar(self, ruta, *opciones):
        salida = io.StringIO()
        call_command("importar_directorio", str(ruta), *opciones, stdout=salida)
        return salida.getvalue()

    def test_importa_conservando_los_id(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = self.crear_excel(carpeta)
            salida = self.importar(ruta)
            self.assertIn("Creados: 2", salida)
            ana = Paciente.objects.get(pk=1532)
            self.assertEqual((ana.apellido_paterno, ana.apellido_materno, ana.nombre), ("RAMIREZ", "LOPEZ", "ANA SOFIA"))
            self.assertEqual((ana.telefono, ana.telefono_2), ("5500000301", "5500000302"))
            self.assertEqual(ana.municipio, "TULTITLAN")
            self.assertEqual(ana.fecha_nacimiento, datetime.date(1990, 5, 4))
            juan = Paciente.objects.get(pk=1533)
            self.assertEqual(juan.apellido_paterno, "DE LA CRUZ")
            self.assertEqual(juan.empresa.nombre, "TRANSPORTES DEMO")
            self.assertEqual(juan.fecha_nacimiento, datetime.date(1971, 5, 4))
            # Correrlo otra vez no duplica a nadie.
            self.assertIn("Saltados (ID ya existía): 2", self.importar(ruta))
            self.assertEqual(Paciente.objects.filter(pk__in=[1532, 1533]).count(), 2)

    def test_modo_prueba_no_guarda(self):
        antes = Paciente.objects.count()
        with tempfile.TemporaryDirectory() as carpeta:
            salida = self.importar(self.crear_excel(carpeta), "--prueba")
        self.assertIn("no se guardó nada", salida)
        self.assertEqual(Paciente.objects.count(), antes)

    def test_separar_nombre_completo(self):
        self.assertEqual(separar_nombre("DE LA CRUZ LOPEZ JUAN CARLOS"), ("DE LA CRUZ", "LOPEZ", "JUAN CARLOS"))
        self.assertEqual(separar_nombre("PEREZ JUAN"), ("PEREZ", "", "JUAN"))
        self.assertEqual(separar_nombre("JUAN CARLOS DE LA CRUZ LOPEZ", nombre_primero=True),
                         ("DE LA CRUZ", "LOPEZ", "JUAN CARLOS"))
