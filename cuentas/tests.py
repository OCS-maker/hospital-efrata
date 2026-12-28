import time

from django.test import override_settings
from django.urls import reverse

from cuentas.models import Bitacora
from efrata.pruebas import CONTRASENA, BaseEfrata


class SeguridadTests(BaseEfrata):
    def entrar(self, usuario, contrasena):
        return self.client.post(reverse("cuentas:login"), {"username": usuario, "password": contrasena})

    def test_inicio_de_sesion_correcto(self):
        respuesta = self.entrar("caja", CONTRASENA)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    @override_settings(EFRATA_INTENTOS_LOGIN=5)
    def test_se_bloquea_despues_de_varios_intentos(self):
        for _ in range(5):
            self.entrar("caja", "contraseña-equivocada")
        respuesta = self.entrar("caja", CONTRASENA)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Demasiados intentos")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_sitio_privado_no_se_indexa_ni_se_guarda_en_cache(self):
        respuesta = self.client.get(reverse("cuentas:login"))
        self.assertIn("noindex", respuesta["X-Robots-Tag"])
        self.assertIn("no-store", respuesta["Cache-Control"])
        robots = self.client.get("/robots.txt")
        self.assertContains(robots, "Disallow: /")

    def test_politica_de_contenido_solo_permite_recursos_propios(self):
        respuesta = self.client.get(reverse("cuentas:login"))
        politica = respuesta["Content-Security-Policy"]
        self.assertIn("default-src 'self'", politica)
        self.assertIn("frame-ancestors 'none'", politica)

    @override_settings(EFRATA_MINUTOS_INACTIVIDAD=60)
    def test_sesion_inactiva_se_cierra(self):
        self.client.force_login(self.caja)
        self.assertEqual(self.client.get(reverse("operacion:caja")).status_code, 200)
        sesion = self.client.session
        sesion["ultima_actividad"] = int(time.time()) - 61 * 60
        sesion.save()
        respuesta = self.client.get(reverse("operacion:caja"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("inactividad=1", respuesta["Location"])

    def test_la_cola_automatica_no_cuenta_como_actividad(self):
        self.client.force_login(self.caja)
        sesion = self.client.session
        hace_un_rato = int(time.time()) - 10 * 60
        sesion["ultima_actividad"] = hace_un_rato
        sesion.save()
        self.client.get(reverse("operacion:api_cola"), headers={"X-Consulta-Automatica": "1"})
        self.assertEqual(self.client.session["ultima_actividad"], hace_un_rato)

    def test_bitacora_registra_los_cobros(self):
        registro = self.registrar()
        self.cobrar_todo(registro)
        self.assertTrue(Bitacora.objects.filter(accion="REGISTRO", usuario=self.recepcion).exists())
        self.assertTrue(Bitacora.objects.filter(accion="COBRO", usuario=self.caja).exists())
