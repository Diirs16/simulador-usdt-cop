"""Pruebas de ``credenciales.py``, ``binance_privado.py`` y ``herramientas/guardar_credenciales.py``.

Solo usan claves FALSAS generadas aquí, archivos temporales, un almacén de clave maestra en
memoria y un servidor HTTP local (127.0.0.1): no tocan el Administrador de credenciales real,
el archivo ``secretos/`` del proyecto ni la red de Binance.

Ejecutar con:  python -m unittest pruebas.tests_credenciales -v  (desde la raíz)
"""

import contextlib
import copy
import importlib.util
import io
import json
import logging
import os
import pickle
import socket
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from simulador import api, binance_privado as bp, credenciales as cr, motor
from simulador.api import ErrorConsulta

RAIZ = Path(__file__).resolve().parent.parent


def claves_falsas():
    """Key y Secret falsos y distintivos (nuevos en cada prueba)."""
    sufijo = os.urandom(8).hex()
    return f"TEST_KEY_{sufijo}_abcd1234", f"TEST_SECRET_{sufijo}_NO_DEBE_FILTRARSE"


PERMISOS_LECTURA = {"ipRestrict": False, "enableReading": True, "enableWithdrawals": False,
                    "enableSpotAndMarginTrading": False, "enableMargin": False,
                    "enableFutures": False, "enableInternalTransfer": False,
                    "permitsUniversalTransfer": False, "enableVanillaOptions": False,
                    "enablePortfolioMarginTrading": False}
CUENTA = {"balances": [{"asset": "BTC", "free": "0.1", "locked": "0"},
                       {"asset": "USDT", "free": "12.5", "locked": "2.25"}]}


class Base(unittest.TestCase):
    def setUp(self):
        cr.olvidar_secretos()
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.ruta = self.dir / "secretos" / "binance.enc"
        self.almacen = cr.AlmacenMemoria()
        self.key, self.secret = claves_falsas()
        # Ninguna prueba debe ver el keyring ni la carpeta secretos/ reales.
        self._env = mock.patch.dict(os.environ, {cr.VAR_DIR_SECRETOS: str(self.dir / "secretos")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()
        cr.olvidar_secretos()

    def guardar(self):
        return cr.guardar_credenciales(self.key, self.secret, self.ruta, self.almacen)

    def cargar(self):
        return cr.cargar_credenciales(self.ruta, self.almacen)

    def sin_secretos(self, texto, *otros):
        for valor in (self.key, self.secret) + otros:
            self.assertNotIn(valor, texto)


# ---------------------------------------------------------------------------
# Cifrado y almacenamiento
# ---------------------------------------------------------------------------

class TestCifrado(Base):
    def test_ida_y_vuelta(self):
        res = self.guardar()
        self.assertEqual(res.key_enmascarada, "****1234")
        self.assertTrue(self.ruta.is_file())
        self.assertIsNotNone(self.almacen.clave)
        c = self.cargar()
        self.assertEqual((c.api_key, c.api_secret), (self.key, self.secret))

    def test_disco_sin_texto_plano(self):
        self.guardar()
        datos = self.ruta.read_bytes()
        for valor in (self.key, self.secret):
            for forma in (valor.encode(), valor.encode("utf-16-le"), valor[:16].encode(),
                          valor[-16:].encode()):
                self.assertNotIn(forma, datos)
        self.assertNotIn(self.almacen.clave, datos)  # la clave maestra no va junto al archivo
        # No quedan temporales en la carpeta.
        self.assertEqual([p.name for p in self.ruta.parent.iterdir()], ["binance.enc"])

    def test_reutiliza_clave_maestra_y_reescribe(self):
        self.guardar()
        maestra = self.almacen.clave
        key2, secret2 = claves_falsas()
        cr.guardar_credenciales(key2, secret2, self.ruta, self.almacen)
        self.assertEqual(self.almacen.clave, maestra)
        self.assertEqual(self.cargar().api_key, key2)

    def test_valores_invalidos(self):
        for k, s in (("", "x" * 20), ("a b", "x" * 20), ("k" * 20, "   "), (None, "x")):
            with self.assertRaises(cr.ErrorCredenciales):
                cr.guardar_credenciales(k, s, self.ruta, self.almacen)
        self.assertFalse(self.ruta.exists())

    def test_espacios_alrededor_se_quitan(self):
        cr.guardar_credenciales(f"  {self.key}\n", f"\t{self.secret} ", self.ruta, self.almacen)
        self.assertEqual(self.cargar().api_secret, self.secret)

    def test_borrar(self):
        self.guardar()
        self.assertTrue(cr.borrar_credenciales(self.ruta, self.almacen))
        self.assertFalse(self.ruta.exists())
        self.assertIsNone(self.almacen.clave)
        self.assertFalse(cr.borrar_credenciales(self.ruta, self.almacen))

    def test_ruta_defecto_variable_entorno(self):
        self.assertEqual(cr.ruta_defecto(), self.dir / "secretos" / "binance.enc")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)}, clear=True):
            self.assertEqual(cr.ruta_defecto(), self.dir / "SimuladorUSDT" / "secretos" / "binance.enc")
        os.environ.pop(cr.VAR_DIR_SECRETOS)
        real = cr.ruta_defecto().resolve()
        self.assertNotIn(RAIZ.resolve(), real.parents)       # fuera del proyecto
        self.assertNotIn("onedrive", str(real).lower())      # y fuera de OneDrive

    @unittest.skipUnless(os.name == "nt", "icacls solo en Windows")
    def test_permisos_restringidos_windows(self):
        res = self.guardar()
        self.assertTrue(res.permisos_restringidos)
        import subprocess
        salida = subprocess.run(["icacls", str(self.ruta)], capture_output=True, text=True,
                                errors="replace").stdout
        self.assertIn(os.environ["USERNAME"], salida)
        self.assertNotIn("Everyone", salida)
        self.assertNotIn("BUILTIN\\Users", salida)


class TestErroresGenericos(Base):
    def assert_generico(self, ctx, mensaje):
        e = ctx.exception
        self.assertEqual(str(e), mensaje)
        self.assertIsNone(e.__cause__)
        self.assertTrue(e.__suppress_context__ or e.__context__ is None)
        self.sin_secretos(cr.formatear_excepcion(e))

    def test_no_configuradas(self):
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            self.cargar()
        self.assert_generico(ctx, cr.NO_CONFIGURADAS)

    def test_archivo_corrupto(self):
        self.guardar()
        datos = bytearray(self.ruta.read_bytes())
        datos[-10] ^= 0x01
        self.ruta.write_bytes(bytes(datos))
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            self.cargar()
        self.assert_generico(ctx, cr.NO_DESCIFRABLES)
        for basura in (b"", b"no es fernet", b"SIMULADOR-BINANCE-v1\nxxxx"):
            self.ruta.write_bytes(basura)
            with self.assertRaises(cr.ErrorCredenciales) as ctx:
                self.cargar()
            self.assert_generico(ctx, cr.NO_DESCIFRABLES)

    def test_clave_maestra_ausente(self):
        self.guardar()
        self.almacen.clave = None
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            self.cargar()
        self.assert_generico(ctx, cr.SIN_CLAVE_MAESTRA)

    def test_clave_maestra_incorrecta(self):
        self.guardar()
        self.almacen.clave = cr.generar_clave_maestra()
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            self.cargar()
        self.assert_generico(ctx, cr.NO_DESCIFRABLES)

    def test_clave_maestra_mal_formada(self):
        self.guardar()
        self.almacen.clave = b"no-es-una-clave-fernet"
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            self.cargar()
        self.assert_generico(ctx, cr.CLAVE_MAESTRA_INVALIDA)

    def test_almacen_que_falla_al_escribir(self):
        class Roto(cr.AlmacenMemoria):
            def escribir(self, clave):
                raise RuntimeError("backend caído")
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            cr.guardar_credenciales(self.key, self.secret, self.ruta, Roto())
        self.assert_generico(ctx, cr.SIN_ALMACEN)
        self.assertFalse(self.ruta.exists())  # nunca un archivo cifrado con clave perdida


class TestAlmacenes(Base):
    def test_variable_de_entorno(self):
        maestra = cr.generar_clave_maestra()
        entorno = {cr.VAR_CLAVE_MAESTRA: maestra.decode()}
        alm = cr.AlmacenEntorno(entorno)
        with self.assertRaises(cr.ErrorCredenciales):  # no la crea: la define el usuario
            cr.AlmacenEntorno({}).escribir(maestra)
        cr.guardar_credenciales(self.key, self.secret, self.ruta, alm)
        self.assertEqual(cr.cargar_credenciales(self.ruta, alm).api_secret, self.secret)
        entorno[cr.VAR_CLAVE_MAESTRA] = cr.generar_clave_maestra().decode()
        with self.assertRaises(cr.ErrorCredenciales):
            cr.cargar_credenciales(self.ruta, alm)

    def test_sin_keyring_usa_entorno(self):
        with mock.patch.object(cr, "AlmacenKeyring", side_effect=ImportError):
            self.assertIsInstance(cr.almacen_defecto(), cr.AlmacenEntorno)

    def test_keyring_simulado(self):
        class Backend:
            priority = 5

        class KeyringFalso:
            def __init__(self):
                self.datos = {}

            def get_keyring(self):
                return Backend()

            def get_password(self, s, u):
                return self.datos.get((s, u))

            def set_password(self, s, u, v):
                self.datos[(s, u)] = v

            def delete_password(self, s, u):
                del self.datos[(s, u)]

        kr = KeyringFalso()
        alm = cr.AlmacenKeyring(kr)
        cr.guardar_credenciales(self.key, self.secret, self.ruta, alm)
        self.assertIn((cr.SERVICIO_KEYRING, cr.USUARIO_KEYRING), kr.datos)
        self.assertEqual(cr.cargar_credenciales(self.ruta, alm).api_key, self.key)
        cr.borrar_credenciales(self.ruta, alm)
        self.assertEqual(kr.datos, {})

    def test_keyring_texto_plano_se_descarta(self):
        class PlaintextKeyring:  # imita keyrings.alt.file.PlaintextKeyring
            priority = 0.5

        class KR:
            def get_keyring(self):
                return PlaintextKeyring()
        with self.assertRaises(RuntimeError):
            cr.AlmacenKeyring(KR())

    def test_keyring_sin_backend_se_descarta(self):
        class Fail:
            priority = 0

        class KR:
            def get_keyring(self):
                return Fail()
        with self.assertRaises(RuntimeError):
            cr.AlmacenKeyring(KR())


# ---------------------------------------------------------------------------
# Que nada filtre los valores
# ---------------------------------------------------------------------------

class TestNoFiltra(Base):
    def test_repr_str_format(self):
        self.guardar()
        c = self.cargar()
        for texto in (repr(c), str(c), f"{c}", f"{c!r}", "%s" % (c,), "{}".format(c), repr([c]),
                      repr({"c": c})):
            self.sin_secretos(texto)
        self.assertIn("****1234", repr(c))

    def test_no_serializable_ni_copiable(self):
        self.guardar()
        c = self.cargar()
        with self.assertRaises(TypeError):
            pickle.dumps(c)
        with self.assertRaises(TypeError):
            copy.copy(c)
        with self.assertRaises(TypeError):
            copy.deepcopy(c)
        with self.assertRaises(TypeError) as ctx:
            json.dumps(c)
        self.sin_secretos(str(ctx.exception))
        with self.assertRaises((AttributeError, TypeError)):
            vars(c)
        with self.assertRaises(AttributeError):
            c.api_key = "otro"

    def test_sanitizar(self):
        self.guardar()
        self.cargar()  # registra los secretos
        firma = "a" * 32 + "b" * 32
        texto = (f"url=https://x/api?timestamp=1&signature={firma} X-MBX-APIKEY: {self.key} "
                 f"secret={self.secret} otro {self.secret} {{'X-MBX-APIKEY': '{self.key}'}} "
                 f"api_key=\"{self.key}\" " + "Z9" * 32)
        limpio = cr.sanitizar(texto)
        self.sin_secretos(limpio, firma, "Z9" * 32)
        self.assertIn("signature=****", limpio)
        self.assertEqual(cr.sanitizar("Precio 3.463,00 COP"), "Precio 3.463,00 COP")

    def test_sanitizar_con_extra_sin_registro(self):
        self.assertEqual(cr.sanitizar("hola clave-extra-xyz", "clave-extra-xyz"), "hola ****")

    def test_logging_stdout_stderr_y_trazas(self):
        self.guardar()
        registro = io.StringIO()
        log = logging.getLogger("pruebas.credenciales")
        log.propagate = False
        manejador = logging.StreamHandler(registro)
        manejador.addFilter(cr.FiltroSecretos())
        log.addHandler(manejador)
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                c = self.cargar()
                print(c)
                print(repr(c), file=sys_stderr())
                log.warning("cargadas %s / %r", c, c)
                log.error("valor directo %s", c.api_secret)
                try:
                    raise ValueError(f"fallo con {c.api_key} y {c.api_secret}")
                except ValueError:
                    log.exception("con traza")
                    traza = cr.formatear_excepcion(__import__("sys").exc_info()[1])
                self.ruta.write_bytes(b"corrupto")
                try:
                    self.cargar()
                except cr.ErrorCredenciales as e:
                    print(cr.formatear_excepcion(e), file=sys_stderr())
        finally:
            log.removeHandler(manejador)
        for texto in (registro.getvalue(), out.getvalue(), err.getvalue(), traza):
            self.sin_secretos(texto)
        self.assertIn("con traza", registro.getvalue())
        self.assertIn("ValueError", registro.getvalue())


def sys_stderr():
    import sys
    return sys.stderr


# ---------------------------------------------------------------------------
# Firma HMAC
# ---------------------------------------------------------------------------

class TestFirma(unittest.TestCase):
    def test_vector_documentacion_binance(self):
        # Ejemplo público de la documentación de la API spot de Binance (clave de ejemplo).
        secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
        query = ("symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1"
                 "&recvWindow=5000&timestamp=1499827319559")
        self.assertEqual(bp.firmar(secret, query),
                         "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71")

    def test_vector_rfc4231_caso_2(self):
        self.assertEqual(bp.firmar("Jefe", "what do ya want for nothing?"),
                         "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")


# ---------------------------------------------------------------------------
# Cliente de solo lectura (transporte simulado)
# ---------------------------------------------------------------------------

class TransporteFalso:
    """Responde según la ruta; guarda las peticiones para inspeccionarlas."""

    def __init__(self, permisos=None, cuenta=None, error=None):
        self.permisos = PERMISOS_LECTURA if permisos is None else permisos
        self.cuenta = CUENTA if cuenta is None else cuenta
        self.error = error
        self.peticiones = []

    def __call__(self, url, cabeceras, timeout):
        self.peticiones.append((url, dict(cabeceras), timeout))
        if self.error:
            raise self.error
        ruta = urllib.parse.urlsplit(url).path
        datos = self.permisos if ruta == bp.RUTA_RESTRICCIONES else self.cuenta
        return json.dumps(datos).encode()


class TestCliente(Base):
    def cliente(self, transporte, **kw):
        cred = cr.Credenciales(self.key, self.secret)
        return bp.ClienteBinanceSoloLectura(cred, transporte, url_base="http://127.0.0.1:9",
                                            reloj=lambda: 1_700_000_000.123, **kw)

    def test_peticion_firmada(self):
        t = TransporteFalso()
        self.cliente(t).verificar_permisos()
        url, cab, timeout = t.peticiones[0]
        partes = urllib.parse.urlsplit(url)
        self.assertEqual(partes.path, "/sapi/v1/account/apiRestrictions")
        query, _, firma = partes.query.rpartition("&signature=")
        self.assertEqual(firma, bp.firmar(self.secret, query))
        params = dict(urllib.parse.parse_qsl(query))
        self.assertEqual(params, {"recvWindow": "5000", "timestamp": "1700000000123"})
        self.assertEqual(cab["X-MBX-APIKEY"], self.key)
        self.assertNotIn(self.secret, url)  # el secret nunca viaja, solo la firma
        self.assertEqual(timeout, bp.TIMEOUT_S)

    def test_acepta_solo_lectura_y_consulta_saldo(self):
        t = TransporteFalso()
        c = self.cliente(t)
        s = c.saldo("USDT")
        self.assertEqual((s.libre, s.bloqueado, s.total), (12.5, 2.25, 14.75))
        self.assertTrue(c.permisos.solo_lectura)
        rutas = [urllib.parse.urlsplit(u).path for u, _, _ in t.peticiones]
        self.assertEqual(rutas, [bp.RUTA_RESTRICCIONES, bp.RUTA_CUENTA])  # permisos primero
        self.assertEqual(c.saldo("ETH").total, 0.0)
        self.sin_secretos(repr(c))

    def test_reloj_adelantado_se_sincroniza_y_reintenta(self):
        servidor_ms = 1_700_000_000_123 - 1_400  # el equipo va 1,4 s adelantado
        normal = TransporteFalso()
        peticiones = []

        def transporte(url, cabeceras, timeout):
            peticiones.append((url, dict(cabeceras)))
            partes = urllib.parse.urlsplit(url)
            if partes.path == bp.RUTA_HORA:
                return json.dumps({"serverTime": servidor_ms}).encode()
            ts = int(dict(urllib.parse.parse_qsl(partes.query))["timestamp"])
            if ts > servidor_ms + 1000:
                raise bp.ErrorConsulta(bp._mensaje_http(400, json.dumps(
                    {"code": -1021, "msg": "Timestamp for this request was 1000ms ahead"}).encode()))
            return normal(url, cabeceras, timeout)

        c = self.cliente(transporte)
        self.assertTrue(c.verificar_permisos().solo_lectura)
        self.assertEqual(c.desfase_ms, -1_400)
        rutas = [urllib.parse.urlsplit(u).path for u, _ in peticiones]
        self.assertEqual(rutas, [bp.RUTA_RESTRICCIONES, bp.RUTA_HORA, bp.RUTA_RESTRICCIONES])
        self.assertNotIn("X-MBX-APIKEY", peticiones[1][1])  # la hora es pública: sin clave
        c.saldo("USDT")
        self.assertEqual(len(peticiones), 4)  # ya sincronizado: no vuelve a pedir la hora

    def test_desfase_persistente_no_reintenta_en_bucle(self):
        error = bp.ErrorConsulta("HTTP 400: x (Binance code=-1021: ahead)")
        llamadas = []

        def transporte(url, cabeceras, timeout):
            llamadas.append(urllib.parse.urlsplit(url).path)
            if urllib.parse.urlsplit(url).path == bp.RUTA_HORA:
                return b'{"serverTime": 1700000000000}'
            raise error

        with self.assertRaises(bp.ErrorConsulta):
            self.cliente(transporte).verificar_permisos()
        self.assertEqual(llamadas, [bp.RUTA_RESTRICCIONES, bp.RUTA_HORA, bp.RUTA_RESTRICCIONES])

    def test_rechaza_trading_y_retiros(self):
        for campo in bp.PERMISOS_PROHIBIDOS + ("enablePermisoNuevoDesconocido",):
            t = TransporteFalso(dict(PERMISOS_LECTURA, **{campo: True}))
            c = self.cliente(t)
            with self.assertRaises(bp.ErrorPermisosPeligrosos) as ctx:
                c.saldo("USDT")
            self.assertIn("RECHAZADA", str(ctx.exception))
            self.sin_secretos(str(ctx.exception), cr.formatear_excepcion(ctx.exception))
            self.assertEqual(len(t.peticiones), 1, campo)  # nunca llegó a /api/v3/account
            self.assertIsNone(c.permisos)
        self.assertTrue(issubclass(bp.ErrorPermisosPeligrosos, ErrorConsulta))

    def test_acepta_lectura_fix(self):
        p = bp.interpretar_permisos(dict(PERMISOS_LECTURA, enableFixReadOnly=True))
        self.assertTrue(p.solo_lectura)

    def test_rechaza_si_faltan_indicadores_o_sin_lectura(self):
        sin = {k: v for k, v in PERMISOS_LECTURA.items() if k != "enableWithdrawals"}
        with self.assertRaises(bp.ErrorPermisosPeligrosos):
            self.cliente(TransporteFalso(sin)).verificar_permisos()
        with self.assertRaises(ErrorConsulta):
            self.cliente(TransporteFalso(dict(PERMISOS_LECTURA, enableReading=False))).verificar_permisos()
        with self.assertRaises(ErrorConsulta):
            self.cliente(TransporteFalso(["no", "dict"])).verificar_permisos()

    def test_error_de_transporte_se_sanitiza(self):
        t = TransporteFalso(error=ErrorConsulta(f"falló {self.key} {self.secret}"))
        with self.assertRaises(ErrorConsulta) as ctx:
            self.cliente(t).verificar_permisos()
        self.sin_secretos(str(ctx.exception), cr.formatear_excepcion(ctx.exception))
        t = TransporteFalso(error=RuntimeError(f"raro {self.secret}"))
        with self.assertRaises(ErrorConsulta) as ctx:
            self.cliente(t).verificar_permisos()
        self.assertIsNone(ctx.exception.__cause__)
        self.sin_secretos(cr.formatear_excepcion(ctx.exception))

    def test_codigo_de_error_binance_en_cuerpo(self):
        t = TransporteFalso(permisos={"code": -1021, "msg": f"Timestamp fuera {self.key}"})
        with self.assertRaisesRegex(ErrorConsulta, "-1021") as ctx:
            self.cliente(t).verificar_permisos()
        self.sin_secretos(str(ctx.exception))

    def test_json_invalido(self):
        with self.assertRaisesRegex(ErrorConsulta, "JSON"):
            self.cliente(lambda u, c, t: b"<html>captcha</html>").verificar_permisos()

    def test_solo_acepta_credenciales(self):
        with self.assertRaises(TypeError):
            bp.ClienteBinanceSoloLectura((self.key, self.secret))


# ---------------------------------------------------------------------------
# Transporte real contra un servidor local (401, timeout, red caída)
# ---------------------------------------------------------------------------

class Manejador(BaseHTTPRequestHandler):
    modo = "ok"

    def log_message(self, *_):  # el servidor de prueba tampoco registra la URL firmada
        pass

    def do_GET(self):
        modo = type(self).modo
        if modo == "lento":
            time.sleep(1.5)
        if modo == "401":
            # Peor caso: el servidor devuelve la clave y la query firmada en el mensaje.
            cuerpo = json.dumps({"code": -2015, "msg": f"Invalid API-key {self.headers.get('X-MBX-APIKEY')} "
                                                       f"path {self.path}"}).encode()
            self.send_response(401)
        elif modo == "429":
            cuerpo = b'{"code": -1003, "msg": "Too many requests"}'
            self.send_response(429)
        else:
            ruta = urllib.parse.urlsplit(self.path).path
            cuerpo = json.dumps(PERMISOS_LECTURA if ruta == bp.RUTA_RESTRICCIONES else CUENTA).encode()
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        try:
            self.wfile.write(cuerpo)
        except OSError:
            pass


class TestServidorLocal(Base):
    @classmethod
    def setUpClass(cls):
        cls.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        cls.servidor.daemon_threads = True
        cls.url = f"http://127.0.0.1:{cls.servidor.server_address[1]}"
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def cliente(self, timeout=3.0, url=None):
        return bp.ClienteBinanceSoloLectura(cr.Credenciales(self.key, self.secret),
                                            url_base=url or self.url, timeout=timeout)

    def assert_sanitizado(self, ctx):
        e = ctx.exception
        self.assertIsInstance(e, ErrorConsulta)
        self.assertIsNone(e.__cause__)
        texto = str(e) + cr.formatear_excepcion(e)
        self.sin_secretos(texto)
        self.assertNotIn("signature=", texto.replace("signature=****", ""))
        return texto

    def test_ok_extremo_a_extremo(self):
        Manejador.modo = "ok"
        self.assertEqual(self.cliente().saldo().libre, 12.5)

    def test_http_401(self):
        Manejador.modo = "401"
        with self.assertRaises(ErrorConsulta) as ctx:
            self.cliente().verificar_permisos()
        texto = self.assert_sanitizado(ctx)
        self.assertIn("401", texto)
        self.assertNotIn("&signature=", texto.replace("signature=****", ""))

    def test_http_429(self):
        Manejador.modo = "429"
        with self.assertRaisesRegex(ErrorConsulta, "límite") as ctx:
            self.cliente().verificar_permisos()
        self.assert_sanitizado(ctx)

    def test_timeout(self):
        Manejador.modo = "lento"
        with self.assertRaisesRegex(ErrorConsulta, "Tiempo de espera") as ctx:
            self.cliente(timeout=0.3).verificar_permisos()
        self.assert_sanitizado(ctx)

    def test_sin_conexion(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
        s.close()  # puerto libre y cerrado: conexión rechazada
        with self.assertRaises(ErrorConsulta) as ctx:
            self.cliente(timeout=2, url=f"http://127.0.0.1:{puerto}").verificar_permisos()
        self.assert_sanitizado(ctx)

    def test_verificar_configuracion_nunca_lanza(self):
        Manejador.modo = "ok"
        self.guardar()
        est = bp.verificar_configuracion(self.ruta, self.almacen, url_base=self.url, timeout=3)
        self.assertTrue(est.configuradas and est.solo_lectura, est.texto)
        self.assertIn("****1234", est.texto)
        self.assertIn("12.50", est.texto)
        self.sin_secretos(est.texto)
        Manejador.modo = "401"
        est = bp.verificar_configuracion(self.ruta, self.almacen, url_base=self.url, timeout=3)
        self.assertFalse(est.solo_lectura)
        self.assertIn("401", est.texto)
        self.sin_secretos(est.texto)


# ---------------------------------------------------------------------------
# El simulador sigue funcionando sin credenciales (modo manual)
# ---------------------------------------------------------------------------

class TestSinCredenciales(Base):
    def test_estado_sin_credenciales_no_lanza(self):
        self.assertFalse(bp.estado_local(self.ruta).configuradas)
        est = bp.verificar_configuracion(self.ruta, self.almacen,
                                         transporte=lambda *a: self.fail("no debe usar la red"))
        self.assertFalse(est.configuradas)
        self.assertIn("no configuradas", est.texto)

    def test_credenciales_corruptas_no_rompen_nada(self):
        self.guardar()
        self.almacen.clave = cr.generar_clave_maestra()
        est = bp.verificar_configuracion(self.ruta, self.almacen,
                                         transporte=lambda *a: self.fail("no debe usar la red"))
        self.assertTrue(est.configuradas)
        self.assertFalse(est.solo_lectura)
        self.sin_secretos(est.texto)

    def test_precios_manuales_siguen_funcionando(self):
        # Ninguna fuente respondió y no hay credenciales: la app queda en modo manual...
        self.assertEqual(api.referencia_operable({}), (None, None, ""))
        # ...y el cálculo con precios escritos a mano funciona igual.
        rs, resumen = motor.simular([motor.Operacion(3463, 3500, 5_000_000)], motor.Parametros())
        self.assertEqual(len(rs), 1)
        self.assertGreater(rs[0].usdt_netos, 0)
        self.assertEqual(rs[0].operacion.precio_compra, 3463)
        self.assertIsNotNone(resumen)


# ---------------------------------------------------------------------------
# Script interactivo (getpass simulado, nunca con claves reales)
# ---------------------------------------------------------------------------

def cargar_script():
    spec = importlib.util.spec_from_file_location(
        "guardar_credenciales_prueba", RAIZ / "herramientas" / "guardar_credenciales.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestScript(Base):
    def setUp(self):
        super().setUp()
        self.mod = cargar_script()

    def ejecutar(self, argv=(), respuestas=None, terminal=True):
        respuestas = list(respuestas if respuestas is not None else (self.key, self.secret))
        indicaciones = []

        def pedir(texto):
            indicaciones.append(texto)
            return respuestas.pop(0)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            codigo = self.mod.main(list(argv), pedir=pedir, es_terminal=terminal, ruta=self.ruta,
                                   almacen=self.almacen)
        return codigo, out.getvalue() + err.getvalue(), indicaciones

    def test_guarda_y_confirma_enmascarado(self):
        codigo, salida, indicaciones = self.ejecutar()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("Credenciales guardadas (key ****1234)", salida)
        self.assertEqual(indicaciones, ["API Key: ", "Secret Key: "])
        self.sin_secretos(salida, self.almacen.clave.decode())
        self.assertEqual(self.cargar().api_secret, self.secret)

    def test_pegado_doble_se_corrige(self):
        codigo, salida, _ = self.ejecutar(respuestas=(self.key * 2, " " + self.secret * 2 + " "))
        self.assertEqual(codigo, 0, salida)
        self.assertIn("se pegó dos veces", salida)
        self.sin_secretos(salida)
        c = self.cargar()
        self.assertEqual((c.api_key, c.api_secret), (self.key, self.secret))

    def test_rechaza_sin_terminal(self):
        codigo, salida, indicaciones = self.ejecutar(terminal=False)
        self.assertEqual(codigo, 2)
        self.assertEqual(indicaciones, [])
        self.assertFalse(self.ruta.exists())

    def test_valor_vacio(self):
        codigo, salida, _ = self.ejecutar(respuestas=("", self.secret))
        self.assertEqual(codigo, 1)
        self.sin_secretos(salida)
        self.assertFalse(self.ruta.exists())

    def test_cancelar(self):
        def pedir(_):
            raise KeyboardInterrupt
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            codigo = self.mod.main([], pedir=pedir, es_terminal=True, ruta=self.ruta,
                                   almacen=self.almacen)
        self.assertEqual(codigo, 130)
        self.assertFalse(self.ruta.exists())

    def test_borrar(self):
        self.ejecutar()
        codigo, salida, _ = self.ejecutar(["--borrar"], respuestas=())
        self.assertEqual(codigo, 0)
        self.assertIn("borradas", salida)
        self.assertFalse(self.ruta.exists())


class TestGitignore(unittest.TestCase):
    def test_patrones(self):
        lineas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
        for patron in (".env", "*.enc", "secretos/", "*.key"):
            self.assertIn(patron, lineas)


if __name__ == "__main__":
    unittest.main()
