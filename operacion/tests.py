import io
import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.urls import reverse
from openpyxl import load_workbook

from catalogos.models import Contador
from efrata.pruebas import BaseEfrata
from operacion import servicios
from operacion.concentrado import COLUMNAS, consulta, filas_excel, filtros_desde, libro_excel
from operacion.models import Factura, Pago, Pase, Registro
from operacion.servicios import ErrorOperacion, LineaCobro
from pacientes.models import Paciente


def siguiente():
    return Contador.objects.get(nombre=Contador.FOLIO_PASE).siguiente


class FolioTests(BaseEfrata):
    def test_el_folio_se_asigna_al_cobrar_en_orden(self):
        primero = self.registrar()
        segundo = self.registrar(estudios=[self.bh.pk], especialidad=self.lab)
        self.assertIsNone(primero.pases.get().folio, "recepción no debe consumir folios")
        self.cobrar_todo(segundo)
        self.cobrar_todo(primero)
        self.assertEqual(segundo.pases.get().folio, 5001)
        self.assertEqual(primero.pases.get().folio, 5002)
        self.assertEqual(siguiente(), 5003)

    def test_un_cobro_rechazado_no_gasta_folio(self):
        registro = self.registrar()
        pase = registro.pases.get()
        with self.assertRaises(ErrorOperacion):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[self.linea(pase, monto=100)])
        self.assertEqual(siguiente(), 5001)
        self.cobrar_todo(registro)
        self.assertEqual(registro.pases.get().folio, 5001)

    def test_el_consecutivo_no_puede_regresar_a_un_folio_usado(self):
        self.cobrar_todo(self.registrar())
        contador = Contador.objects.get(nombre=Contador.FOLIO_PASE)
        contador.siguiente = 5001
        with self.assertRaises(ValidationError):
            contador.clean()
        contador.siguiente = 9000  # adelantarlo sí se permite
        contador.clean()


class RegistroTests(BaseEfrata):
    def test_el_precio_sale_del_catalogo(self):
        pase = self.registrar().pases.get()
        self.assertEqual(pase.costo, Decimal("450.00"))
        self.assertEqual(pase.honorario, Decimal("150.00"))
        self.assertEqual(pase.medico, self.medico)
        self.assertEqual(pase.estado, Pase.PENDIENTE)

    def test_concepto_libre_conserva_numeros(self):
        registro = self.registrar(
            estudios=[], especialidad=self.lab,
            conceptos_libres=[{"descripcion": "Paracetamol 500 mg caja con 10", "precio": "45"}],
        )
        pase = registro.pases.get()
        self.assertEqual(pase.concepto, "PARACETAMOL 500 MG CAJA CON 10")
        self.assertEqual(pase.total, Decimal("45.00"))

    def test_sin_servicios_no_se_registra(self):
        with self.assertRaises(ErrorOperacion):
            servicios.crear_registro(recepcionista=self.recepcion, paciente=self.paciente, servicios=[])

    def test_estudio_de_otra_area_se_rechaza(self):
        with self.assertRaisesMessage(ErrorOperacion, "no pertenece"):
            self.registrar(estudios=[self.bh.pk], especialidad=self.rayos)


class CobroTests(BaseEfrata):
    def test_no_se_cobra_dos_veces(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        with self.assertRaisesMessage(ErrorOperacion, "ya está"):
            self.cobrar_todo(registro, cajero=self.cierre)
        self.assertEqual(Pago.objects.count(), 1)

    def test_recepcion_no_cobra(self):
        with self.assertRaisesMessage(ErrorOperacion, "permiso para cobrar"):
            self.cobrar_todo(self.registrar(), cajero=self.recepcion)

    def test_pago_dividido_en_dos_formas(self):
        registro = self.registrar()
        pase = registro.pases.get()
        linea = LineaCobro(pase_id=pase.pk, pagos=[
            (Pago.EFECTIVO, Decimal("200"), ""), (Pago.DEBITO, Decimal("250"), "AUT123"),
        ])
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[linea])
        pase.refresh_from_db()
        registro.refresh_from_db()
        self.assertEqual(pase.estado, Pase.PAGADO)
        self.assertEqual(registro.estado, Registro.COBRADO)
        self.assertEqual(sorted(pase.pagos.values_list("metodo", flat=True)), [Pago.DEBITO, Pago.EFECTIVO])

    def test_pago_mayor_al_saldo_se_rechaza(self):
        registro = self.registrar()
        with self.assertRaisesMessage(ErrorOperacion, "mayor que el saldo"):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja,
                             lineas=[self.linea(registro.pases.get(), monto=500)])

    def test_descuento_requiere_motivo(self):
        registro = self.registrar()
        linea = self.linea(registro.pases.get(), monto="405", descuento_pct=Decimal("10"))
        with self.assertRaisesMessage(ErrorOperacion, "motivo del descuento"):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[linea])

    def test_descuento_grande_solo_lo_autoriza_cierre(self):
        registro = self.registrar()
        pase = registro.pases.get()
        linea = self.linea(pase, monto="225", descuento_pct=Decimal("50"), motivo_descuento="Convenio")
        with self.assertRaisesMessage(ErrorOperacion, "autoriza"):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[linea])
        servicios.cobrar(registro_id=registro.pk, cajero=self.cierre, lineas=[linea])
        pase.refresh_from_db()
        self.assertEqual(pase.total, Decimal("225.00"))
        self.assertEqual(pase.motivo_descuento, "Convenio")

    def test_anticipo_y_liquidacion_conservan_el_folio(self):
        registro = self.registrar()
        pase = registro.pases.get()
        with self.assertRaisesMessage(ErrorOperacion, "faltan"):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[self.linea(pase, monto=200)])
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja,
                         lineas=[self.linea(pase, monto=200, anticipo=True)])
        pase.refresh_from_db()
        registro.refresh_from_db()
        self.assertEqual(pase.estado, Pase.PARCIAL)
        self.assertEqual(registro.estado, Registro.PARCIAL)
        folio = pase.folio
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja,
                         lineas=[self.linea(pase, monto=250, metodo=Pago.TRANSFERENCIA)])
        pase.refresh_from_db()
        self.assertEqual(pase.estado, Pase.PAGADO)
        self.assertEqual(pase.folio, folio)
        self.assertEqual(pase.pagado, Decimal("450.00"))
        self.assertEqual(siguiente(), 5002, "liquidar no debe gastar otro folio")

    def test_paga_directo_al_medico_caja_cobra_solo_lo_del_hospital(self):
        registro = self.registrar()
        pase = registro.pases.get()
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[
            self.linea(pase, monto=250, paga_directo_medico=True, honorario=Decimal("200")),
        ])
        pase.refresh_from_db()
        self.assertEqual(pase.total, Decimal("250.00"))
        self.assertEqual(pase.honorario, Decimal("200.00"))
        self.assertEqual(pase.honorario_estado, Pase.H_DIRECTO)
        resumen = servicios.resumen_corte(self.fecha, self.turno)
        self.assertEqual(resumen["totales"][Pago.EFECTIVO], Decimal("250.00"))
        self.assertEqual(resumen["directo_medico"], Decimal("200.00"))

    def test_paga_directo_exige_el_honorario(self):
        registro = self.registrar(estudios=[self.bh.pk], especialidad=self.lab)  # sin honorario
        with self.assertRaisesMessage(ErrorOperacion, "honorario"):
            servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[
                self.linea(registro.pases.get(), paga_directo_medico=True),
            ])

    def test_se_puede_cobrar_solo_una_parte_del_registro(self):
        registro = servicios.crear_registro(recepcionista=self.recepcion, paciente=self.paciente, servicios=[
            {"especialidad_id": self.rayos.pk, "estudios": [self.tele.pk]},
            {"especialidad_id": self.lab.pk, "estudios": [self.bh.pk]},
        ])
        rayos, lab = registro.pases.order_by("orden")
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[self.linea(rayos)])
        registro.refresh_from_db()
        self.assertEqual(registro.estado, Registro.PARCIAL, "sigue en la cola por el laboratorio")
        servicios.cobrar(registro_id=registro.pk, cajero=self.caja, lineas=[self.linea(lab)])
        registro.refresh_from_db()
        self.assertEqual(registro.estado, Registro.COBRADO)


class CorteTests(BaseEfrata):
    def cerrar(self, usuario, contado="950"):
        return servicios.cerrar_corte(fecha=self.fecha, turno=self.turno, usuario=usuario,
                                      fondo_inicial="500", efectivo_contado=contado)

    def test_solo_cierre_cierra_el_corte(self):
        self.cobrar_todo(self.registrar())
        with self.assertRaisesMessage(ErrorOperacion, "permiso de cierre"):
            self.cerrar(self.caja)

    def test_corte_cuadrado_bloquea_sus_cobros(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        corte = self.cerrar(self.cierre)
        self.assertEqual(corte.efectivo_esperado, Decimal("950.00"))
        self.assertEqual(corte.diferencia, Decimal("0.00"))
        self.assertEqual(Pago.objects.filter(corte=corte).count(), 1)
        with self.assertRaisesMessage(ErrorOperacion, "corte cerrado"):
            servicios.cancelar_pase(pase_id=registro.pases.get().pk, usuario=self.cierre, motivo="Error de captura")
        with self.assertRaisesMessage(ErrorOperacion, "No hay cobros pendientes"):
            self.cerrar(self.cierre)

    def test_faltante_queda_registrado(self):
        self.cobrar_todo(self.registrar())
        corte = self.cerrar(self.cierre, contado="900")
        self.assertEqual(corte.diferencia, Decimal("-50.00"))

    def test_honorario_pagado_con_efectivo_de_caja_sale_del_corte(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        servicios.pagar_honorarios(pase_ids=[registro.pases.get().pk], usuario=self.cierre,
                                   fecha_pago=self.fecha, semana="51", forma="C")
        resumen = servicios.resumen_corte(self.fecha, self.turno)
        self.assertEqual(resumen["total_salidas"], Decimal("150.00"))
        self.assertEqual(resumen["efectivo_neto"], Decimal("300.00"))


class CancelacionTests(BaseEfrata):
    def test_recepcion_cancela_lo_que_no_se_ha_cobrado(self):
        registro = self.registrar()
        servicios.cancelar_pase(pase_id=registro.pases.get().pk, usuario=self.recepcion, motivo="Se retiró")
        registro.refresh_from_db()
        self.assertEqual(registro.estado, Registro.CANCELADO)

    def test_lo_cobrado_solo_lo_cancela_cierre(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        pase = registro.pases.get()
        self.assertIn("Cierre y facturación", servicios.impedimento_para_cancelar(self.caja, pase))
        with self.assertRaises(ErrorOperacion):
            servicios.cancelar_pase(pase_id=pase.pk, usuario=self.caja, motivo="Error de captura")
        servicios.cancelar_pase(pase_id=pase.pk, usuario=self.cierre, motivo="Error de captura")
        pase.refresh_from_db()
        self.assertEqual(pase.estado, Pase.CANCELADO)
        self.assertFalse(pase.pagos.filter(cancelado=False).exists())
        self.assertEqual(servicios.resumen_corte(self.fecha, self.turno)["total_cobrado"], 0)

    def test_el_motivo_es_obligatorio(self):
        registro = self.registrar()
        with self.assertRaisesMessage(ErrorOperacion, "motivo"):
            servicios.cancelar_pase(pase_id=registro.pases.get().pk, usuario=self.recepcion, motivo="no")

    def test_honorario_pagado_impide_cancelar(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        pase = registro.pases.get()
        servicios.pagar_honorarios(pase_ids=[pase.pk], usuario=self.cierre, fecha_pago=self.fecha,
                                   semana="51", forma="B")
        pase.refresh_from_db()
        self.assertIn("honorario", servicios.impedimento_para_cancelar(self.cierre, pase))


class HonorariosTests(BaseEfrata):
    def test_pagar_honorario_pasa_a_verde(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        pase = registro.pases.get()
        servicios.pagar_honorarios(pase_ids=[pase.pk], usuario=self.contabilidad, fecha_pago=self.fecha,
                                   semana="51", forma="B", recibo="rh-120")
        pase.refresh_from_db()
        self.assertEqual(pase.honorario_estado, Pase.H_PAGADO)
        self.assertEqual(pase.honorario_recibo, "RH-120")
        with self.assertRaisesMessage(ErrorOperacion, "ya estaban pagados"):
            servicios.pagar_honorarios(pase_ids=[pase.pk], usuario=self.contabilidad, fecha_pago=self.fecha,
                                       semana="51", forma="B")

    def test_no_se_paga_lo_que_no_se_ha_cobrado(self):
        pase = self.registrar().pases.get()
        with self.assertRaises(ErrorOperacion):
            servicios.pagar_honorarios(pase_ids=[pase.pk], usuario=self.contabilidad, fecha_pago=self.fecha,
                                       semana="51", forma="B")

    def test_caja_no_paga_honorarios(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        with self.assertRaisesMessage(ErrorOperacion, "permiso"):
            servicios.pagar_honorarios(pase_ids=[registro.pases.get().pk], usuario=self.caja,
                                       fecha_pago=self.fecha, semana="51", forma="B")


class FacturaTests(BaseEfrata):
    DATOS = {"rfc": "SAPG850314XY2", "razon_social": "María Guadalupe Sánchez Pérez", "codigo_postal": "54800"}

    def test_un_pase_solo_entra_en_una_factura(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        pase = registro.pases.get()
        factura = servicios.capturar_factura(pase_ids=[pase.pk], usuario=self.cierre, datos=self.DATOS)
        self.assertEqual(factura.estado, Factura.SOLICITADA)
        with self.assertRaises(ErrorOperacion):
            servicios.capturar_factura(pase_ids=[pase.pk], usuario=self.cierre, datos=self.DATOS)

    def test_rfc_invalido(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        with self.assertRaisesMessage(ErrorOperacion, "RFC"):
            servicios.capturar_factura(pase_ids=[registro.pases.get().pk], usuario=self.cierre,
                                       datos={**self.DATOS, "rfc": "ABC"})

    def test_caja_sin_permiso_no_factura(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        with self.assertRaises(ErrorOperacion):
            servicios.capturar_factura(pase_ids=[registro.pases.get().pk], usuario=self.caja, datos=self.DATOS)


class ConcentradoTests(BaseEfrata):
    def test_excel_con_columnas_de_la_base_maestra(self):
        self.cobrar_todo(self.registrar())
        filtros = filtros_desde(QueryDict(f"desde={self.fecha:%Y-%m-%d}&hasta={self.fecha:%Y-%m-%d}"))
        qs = consulta(filtros)
        filas = list(filas_excel(qs))
        self.assertEqual(len(filas), 2, "una fila de ingreso y otra del honorario")
        (_, ingreso), (tipo, honorario) = filas
        self.assertEqual(ingreso["FOLIO"], 5001)
        self.assertEqual(ingreso["INGRESO"], Decimal("450.00"))
        self.assertEqual(ingreso["FACTURA"], "SF")
        self.assertEqual(ingreso["RECEP"], "LRO")
        self.assertEqual(tipo, Pase.H_POR_PAGAR)
        self.assertEqual(honorario["GASTO"], Decimal("150.00"))

        libro = load_workbook(io.BytesIO(libro_excel(qs, filtros, "CRD")))
        hoja = libro["Concentrado"]
        encabezados = [c.value for c in hoja[1]]
        self.assertEqual(encabezados, [nombre for nombre, _ in COLUMNAS])
        for columna in ("RECEP", "TRNO", "QNA", "FOLIO", "PACIENTE", "MEDICO", "INGRESO", "GASTO", "TPV", "TRANSF", "M"):
            self.assertIn(columna, encabezados)
        self.assertEqual(hoja.max_row, 3)


class VistasTests(BaseEfrata):
    def test_anonimo_va_al_inicio_de_sesion(self):
        respuesta = self.client.get(reverse("operacion:caja"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("cuentas:login"), respuesta["Location"])

    def test_permisos_por_rol(self):
        casos = {
            "operacion:recepcion": {"recepcion": 200, "caja": 403, "cierre": 403, "contabilidad": 403, "admin": 200},
            "operacion:caja": {"recepcion": 403, "caja": 200, "cierre": 200, "contabilidad": 403, "admin": 200},
            "operacion:corte": {"recepcion": 403, "caja": 200, "cierre": 200, "contabilidad": 403, "admin": 200},
            "operacion:concentrado": {"recepcion": 403, "caja": 403, "cierre": 200, "contabilidad": 200, "admin": 200},
            "operacion:honorarios": {"recepcion": 403, "caja": 403, "cierre": 200, "contabilidad": 200, "admin": 200},
            "operacion:facturas": {"recepcion": 403, "caja": 403, "cierre": 200, "contabilidad": 200, "admin": 200},
            "pacientes:lista": {"recepcion": 200, "caja": 200, "cierre": 200, "contabilidad": 200, "admin": 200},
            "pacientes:nuevo": {"recepcion": 200, "caja": 403, "cierre": 403, "contabilidad": 403, "admin": 200},
            "pacientes:duplicados": {"recepcion": 403, "caja": 403, "cierre": 403, "contabilidad": 403, "admin": 200},
            "cuentas:bitacora": {"recepcion": 403, "caja": 403, "cierre": 403, "contabilidad": 403, "admin": 200},
        }
        for ruta, esperados in casos.items():
            for nombre, codigo in esperados.items():
                with self.subTest(ruta=ruta, usuario=nombre):
                    self.client.force_login(getattr(self, nombre))
                    self.assertEqual(self.client.get(reverse(ruta)).status_code, codigo)

    def test_cada_rol_entra_a_su_pantalla(self):
        destinos = {"recepcion": "operacion:recepcion", "caja": "operacion:caja",
                    "cierre": "operacion:caja", "contabilidad": "operacion:concentrado"}
        for nombre, ruta in destinos.items():
            with self.subTest(usuario=nombre):
                self.client.force_login(getattr(self, nombre))
                self.assertRedirects(self.client.get("/"), reverse(ruta), fetch_redirect_response=False)
        self.client.force_login(self.sin_rol)
        self.assertEqual(self.client.get("/").status_code, 403)

    def test_registro_desde_recepcion_aparece_en_la_cola_de_caja(self):
        self.client.force_login(self.recepcion)
        datos = {"paciente_id": self.paciente.pk,
                 "servicios": [{"especialidad_id": self.rayos.pk, "estudios": [self.tele.pk]}]}
        respuesta = self.client.post(reverse("operacion:api_registrar"), json.dumps(datos),
                                     content_type="application/json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        registro_id = respuesta.json()["registro"]["id"]

        self.client.force_login(self.caja)
        cola = self.client.get(reverse("operacion:api_cola"), headers={"X-Consulta-Automatica": "1"}).json()["cola"]
        self.assertIn(registro_id, [fila["id"] for fila in cola])

    def test_recepcion_recibe_aviso_de_duplicado(self):
        self.client.force_login(self.recepcion)
        datos = {
            "paciente": {"nombre": "Ma. Guadalupe", "apellido_paterno": "Sanches", "apellido_materno": "Peres",
                         "telefono": "5500000101", "confirmar_telefono": "5500000101"},
            "acepta_aviso": True,
            "servicios": [{"especialidad_id": self.rayos.pk, "estudios": [self.tele.pk]}],
        }
        url = reverse("operacion:api_registrar")
        respuesta = self.client.post(url, json.dumps(datos), content_type="application/json")
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["similares"][0]["id"], self.paciente.pk)
        self.assertEqual(Paciente.objects.count(), 1)

        datos["confirmar_nuevo"] = True  # recepción revisó y es otra persona
        respuesta = self.client.post(url, json.dumps(datos), content_type="application/json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(Paciente.objects.count(), 2)

    def test_cobro_desde_caja_e_impresion_del_pase(self):
        registro = self.registrar()
        pase = registro.pases.get()
        self.client.force_login(self.caja)
        respuesta = self.client.post(reverse("operacion:cobrar", args=[registro.pk]), {
            "pases": [pase.pk], f"monto_{pase.pk}_0": "450", f"metodo_{pase.pk}_0": Pago.EFECTIVO,
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("operacion:imprimir_registro", args=[registro.pk]), respuesta["Location"])
        ticket = self.client.get(reverse("operacion:imprimir_registro", args=[registro.pk]))
        self.assertContains(ticket, "5001")
        self.assertContains(ticket, "SANCHEZ PEREZ MARIA GUADALUPE")
        self.assertContains(ticket, "dentro del mes en curso")

    def test_reimpresion_queda_marcada(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        pase = registro.pases.get()
        self.client.force_login(self.caja)
        url = reverse("operacion:api_impresion")
        for _ in range(2):
            self.client.post(url, json.dumps({"pases": [pase.pk]}), content_type="application/json")
        pase.refresh_from_db()
        self.assertEqual(pase.impresiones, 2)
        ticket = self.client.get(reverse("operacion:imprimir_registro", args=[registro.pk]))
        self.assertContains(ticket, "es-reimpresion")
