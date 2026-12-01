"""Pruebas de las firmas Ed25519/RSA, del formato v2 de credenciales, de la sanitización de PEM y
firmas base64, de «Probar credenciales» y de ``guardar_credenciales.py --tipo/--pem``.

Todas las claves se generan AL VUELO en cada prueba (nunca claves reales), los archivos van a una
carpeta temporal, la clave maestra vive en un almacén en memoria y la red se simula con
transportes falsos.

Ejecutar con:  python -m unittest pruebas.tests_firmas -v  (desde la raíz)
"""

import base64
import contextlib
import copy
import io
import json
import logging
import os
import pickle
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

from simulador import binance_privado as bp, credenciales as cr
from simulador.api import ErrorConsulta

from .tests_credenciales import PERMISOS_LECTURA, cargar_script

CUENTA = {"balances": [{"asset": "USDT", "free": "10", "locked": "0"},
                       {"asset": "BNB", "free": "0.5", "locked": "0"}]}


def pem_de(clave, contrasena: bytes | None = None, formato=serialization.PrivateFormat.PKCS8) -> str:
    cifrado = (serialization.BestAvailableEncryption(contrasena) if contrasena
               else serialization.NoEncryption())
    return clave.private_bytes(serialization.Encoding.PEM, formato, cifrado).decode("ascii")


def nueva_ed25519():
    return ed25519.Ed25519PrivateKey.generate()


def nueva_rsa(bits=2048):
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


def firma_cruda(firma_url: str) -> bytes:
    """Deshace el percent-encode y el base64 de una firma tal como viaja en la URL."""
    return base64.b64decode(urllib.parse.unquote(firma_url), validate=True)


class Base(unittest.TestCase):
    def setUp(self):
        cr.olvidar_secretos()
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.ruta = self.dir / "secretos" / "binance.enc"
        self.almacen = cr.AlmacenMemoria()
        self.key = f"TEST_KEY_{os.urandom(8).hex()}_wxyz9876"
        self._env = mock.patch.dict(os.environ, {cr.VAR_DIR_SECRETOS: str(self.dir / "secretos")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()
        cr.olvidar_secretos()

    def sin_secretos(self, texto, *valores):
        for v in (self.key,) + valores:
            self.assertNotIn(v, texto)
        self.assertNotIn("PRIVATE KEY", texto)

    def lineas_pem(self, pem):
        return [ln for ln in pem.splitlines() if ln and not ln.startswith("-----")]


# ---------------------------------------------------------------------------
# Firmas
# ---------------------------------------------------------------------------

class TestFirmas(Base):
    QUERY = "omitZeroBalances=true&recvWindow=5000&timestamp=1700000000123"

    def test_ed25519_pura_verificada_con_clave_publica(self):
        priv = nueva_ed25519()
        cred = cr.Credenciales(self.key, tipo="ed25519", clave_privada_pem=pem_de(priv))
        firma_url = bp.firmar(cred, self.QUERY)
        self.assertNotRegex(firma_url, r"[+/=]")         # percent-encoded: va tal cual en la URL
        cruda = firma_cruda(firma_url)
        self.assertEqual(len(cruda), 64)
        self.assertEqual(len(urllib.parse.unquote(firma_url)), 88)
        # «Pura»: se firma el payload tal cual (no su SHA-256), como el ejemplo Python de Binance.
        priv.public_key().verify(cruda, self.QUERY.encode())
        prehash = hashes.Hash(hashes.SHA256())
        prehash.update(self.QUERY.encode())
        with self.assertRaises(InvalidSignature):
            priv.public_key().verify(cruda, prehash.finalize())
        # Ed25519 es determinista y otra query da otra firma.
        self.assertEqual(bp.firmar(cred, self.QUERY), firma_url)
        self.assertNotEqual(bp.firmar(cred, self.QUERY + "1"), firma_url)

    def test_rsa_pkcs1v15_sha256_verificada(self):
        priv = nueva_rsa()
        cred = cr.Credenciales(self.key, tipo="rsa", clave_privada_pem=pem_de(priv))
        firma_url = bp.firmar(cred, self.QUERY)
        self.assertNotRegex(firma_url, r"[+/=]")
        self.assertEqual(len(urllib.parse.unquote(firma_url)), 344)
        priv.public_key().verify(firma_cruda(firma_url), self.QUERY.encode(), padding.PKCS1v15(),
                                 hashes.SHA256())

    def test_rsa_pkcs1_tradicional_se_convierte_a_pkcs8(self):
        priv = nueva_rsa()
        pem1 = pem_de(priv, formato=serialization.PrivateFormat.TraditionalOpenSSL)
        self.assertIn("BEGIN RSA PRIVATE KEY", pem1)
        cred = cr.Credenciales(self.key, tipo="rsa", clave_privada_pem=pem1)
        self.assertIn("BEGIN PRIVATE KEY", cred._pem)  # PKCS#8 como pide Binance
        priv.public_key().verify(firma_cruda(bp.firmar(cred, "a=1")), b"a=1", padding.PKCS1v15(),
                                 hashes.SHA256())

    def test_hmac_sigue_igual(self):
        secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
        query = ("symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1"
                 "&recvWindow=5000&timestamp=1499827319559")
        esperado = "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"
        self.assertEqual(bp.firmar(secret, query), esperado)
        self.assertEqual(bp.firmar(cr.Credenciales("k" * 64, secret), query), esperado)
        with self.assertRaises(TypeError):
            bp.firmar(123, query)

    def test_tipo_de_clave_equivocado_o_invalido(self):
        ed = pem_de(nueva_ed25519())
        with self.assertRaisesRegex(cr.ErrorCredenciales, "RSA"):
            cr.Credenciales(self.key, tipo="rsa", clave_privada_pem=ed)
        with self.assertRaisesRegex(cr.ErrorCredenciales, "Ed25519"):
            cr.Credenciales(self.key, tipo="ed25519", clave_privada_pem=pem_de(nueva_rsa()))
        with self.assertRaisesRegex(cr.ErrorCredenciales, "corta"):
            cr.Credenciales(self.key, tipo="rsa", clave_privada_pem=pem_de(nueva_rsa(1024)))
        for malo in (None, "", "no es pem", "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"):
            with self.assertRaises(cr.ErrorCredenciales):
                cr.Credenciales(self.key, tipo="ed25519", clave_privada_pem=malo)
        with self.assertRaises(cr.ErrorCredenciales):
            cr.Credenciales(self.key, "secreto-x", tipo="ed25519", clave_privada_pem=ed)
        with self.assertRaises(cr.ErrorCredenciales):
            cr.Credenciales(self.key, tipo="dsa", clave_privada_pem=ed)
        with self.assertRaises(cr.ErrorCredenciales):
            cr.Credenciales(self.key, "secreto-x", clave_privada_pem=ed)

    def test_pem_cifrado(self):
        priv = nueva_ed25519()
        pem = pem_de(priv, b"clave-de-prueba-123")
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            cr.cargar_clave_privada(pem, "ed25519")
        self.assertEqual(str(ctx.exception), cr.PEM_CON_CONTRASENA)
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            cr.cargar_clave_privada(pem, "ed25519", "contraseña-erronea")
        self.assertEqual(str(ctx.exception), cr.PEM_CONTRASENA_INCORRECTA)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__ or ctx.exception.__context__ is None)
        normal, clave = cr.cargar_clave_privada(pem, "ed25519", "clave-de-prueba-123")
        self.assertNotIn("ENCRYPTED", normal)
        self.assertEqual(clave.public_key().public_bytes_raw(), priv.public_key().public_bytes_raw())
        with self.assertRaises(cr.ErrorCredenciales) as ctx:
            cr.cargar_clave_privada(pem_de(priv), "ed25519", "sobra")
        self.assertEqual(str(ctx.exception), cr.PEM_SIN_CONTRASENA)


# ---------------------------------------------------------------------------
# Formato v2 y compatibilidad v1
# ---------------------------------------------------------------------------

class TestFormato(Base):
    def test_ed25519_ida_y_vuelta_sin_texto_plano(self):
        pem = pem_de(nueva_ed25519())
        res = cr.guardar_credenciales(self.key, ruta=self.ruta, almacen=self.almacen, tipo="ed25519",
                                      clave_privada_pem=pem)
        self.assertEqual((res.tipo, res.key_enmascarada), ("ed25519", "****9876"))
        datos = self.ruta.read_bytes()
        self.assertTrue(datos.startswith(b"SIMULADOR-BINANCE-v2\n"))
        for forma in [pem, self.key] + self.lineas_pem(pem):
            self.assertNotIn(forma.encode(), datos)
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        self.assertEqual((c.tipo, c.api_key, c._pem), ("ed25519", self.key, pem))
        with self.assertRaises(AttributeError):
            c.api_secret  # noqa: B018 - las autogeneradas no tienen Secret
        self.sin_secretos(repr(res))

    def test_rsa_ida_y_vuelta(self):
        priv = nueva_rsa()
        cr.guardar_credenciales(self.key, ruta=self.ruta, almacen=self.almacen, tipo="rsa",
                                clave_privada_pem=pem_de(priv))
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        self.assertEqual(c.tipo, "rsa")
        priv.public_key().verify(firma_cruda(bp.firmar(c, "x=1")), b"x=1", padding.PKCS1v15(),
                                 hashes.SHA256())

    def test_hmac_se_guarda_en_v2(self):
        cr.guardar_credenciales(self.key, "SECRETO_HMAC_DE_PRUEBA_123", self.ruta, self.almacen)
        self.assertTrue(self.ruta.read_bytes().startswith(b"SIMULADOR-BINANCE-v2\n"))
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        self.assertEqual((c.tipo, c.api_secret), ("hmac", "SECRETO_HMAC_DE_PRUEBA_123"))

    def test_formato_v1_sigue_cargando(self):
        """Archivo escrito por la versión anterior (cabecera v1, JSON sin «tipo»)."""
        maestra = Fernet.generate_key()
        self.almacen.escribir(maestra)
        secret = "SECRETO_V1_DE_PRUEBA_abcdef"
        token = Fernet(maestra).encrypt(json.dumps({"api_key": self.key, "api_secret": secret}).encode())
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_bytes(b"SIMULADOR-BINANCE-v1\n" + token)
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        self.assertEqual((c.tipo, c.api_key, c.api_secret), ("hmac", self.key, secret))

    def test_v2_con_tipo_desconocido_o_campos_faltantes(self):
        maestra = Fernet.generate_key()
        self.almacen.escribir(maestra)
        self.ruta.parent.mkdir(parents=True)
        for obj in ({"tipo": "dsa", "api_key": self.key}, {"tipo": "ed25519", "api_key": self.key},
                    {"api_key": self.key, "api_secret": "x" * 20}):
            token = Fernet(maestra).encrypt(json.dumps(obj).encode())
            self.ruta.write_bytes(b"SIMULADOR-BINANCE-v2\n" + token)
            with self.assertRaises(cr.ErrorCredenciales) as ctx:
                cr.cargar_credenciales(self.ruta, self.almacen)
            self.assertEqual(str(ctx.exception), cr.NO_DESCIFRABLES)


# ---------------------------------------------------------------------------
# Que nada filtre la clave privada ni las firmas
# ---------------------------------------------------------------------------

class TestNoFiltra(Base):
    def setUp(self):
        super().setUp()
        self.pem = pem_de(nueva_ed25519())
        self.cred = cr.Credenciales(self.key, tipo="ed25519", clave_privada_pem=self.pem)

    def test_repr_str_format_pickle_copy(self):
        c = self.cred
        for texto in (repr(c), str(c), f"{c}", f"{c!r}", "%s" % (c,), "{}".format(c), repr([c]),
                      repr({"c": c}), format(c, ">200")):
            self.sin_secretos(texto, *self.lineas_pem(self.pem))
        self.assertIn("****9876", repr(c))
        self.assertIn("ed25519", repr(c))
        for operacion in (pickle.dumps, copy.copy, copy.deepcopy, json.dumps):
            with self.assertRaises(TypeError) as ctx:
                operacion(c)
            self.sin_secretos(str(ctx.exception))
        with self.assertRaises(AttributeError):
            c._pem_privado = "otro"
        with self.assertRaises(AttributeError):
            del c._pem_privado
        with self.assertRaises((AttributeError, TypeError)):
            vars(c)

    def test_sanitizar_pem_completo_cortado_y_escapado(self):
        lineas = self.lineas_pem(self.pem)
        otro = pem_de(nueva_rsa())  # PEM NO registrado: lo atrapa el patrón
        cortado = otro[: len(otro) // 2]
        for texto in (f"error: {self.pem} fin", f"valor={self.pem!r}", f"x {otro} y",
                      f"x {otro!r} y", f"truncado {cortado}", f"repr {cortado!r}",
                      "solo cuerpo " + "".join(lineas), "una línea " + lineas[0]):
            limpio = cr.sanitizar(texto)
            self.assertNotIn("PRIVATE KEY", limpio.replace("****", ""))
            for ln in lineas + self.lineas_pem(otro)[:3]:
                self.assertNotIn(ln, limpio)

    def test_sanitizar_firmas_base64_y_percent_encoded(self):
        ed = bp.firmar(self.cred, "a=1")
        rsa_cred = cr.Credenciales(self.key, tipo="rsa", clave_privada_pem=pem_de(nueva_rsa()))
        firma_rsa = bp.firmar(rsa_cred, "a=1")
        cr.olvidar_secretos()  # sin registro: deben caer por patrón
        for firma in (ed, urllib.parse.unquote(ed), firma_rsa, urllib.parse.unquote(firma_rsa)):
            for texto in (f"GET /api?x=1&signature={firma}", f"firma {firma} fin", f"'{firma}'"):
                self.assertNotIn(firma, cr.sanitizar(texto))
        # Firmas base64 de 88 / 344 caracteres sueltas (formas exactas del encargo).
        b88 = base64.b64encode(os.urandom(64)).decode()
        b344 = base64.b64encode(os.urandom(256)).decode()
        self.assertEqual((len(b88), len(b344)), (88, 344))
        for b in (b88, b344, urllib.parse.quote(b88, safe=""), urllib.parse.quote(b344, safe="")):
            self.assertNotIn(b, cr.sanitizar(f"x {b} y"))

    def test_sanitizar_no_rompe_texto_normal(self):
        for texto in ("Precio 3.463,00 COP", "https://api.binance.com/sapi/v1/account/apiRestrictions",
                      "Saldo 12,50 USDT · desfase +120 ms", "Permisos (apiRestrictions): solo lectura",
                      "a" * 40 + "/" + "b" * 30):
            self.assertEqual(cr.sanitizar(texto), texto)

    def test_logging_y_trazas(self):
        registro = io.StringIO()
        log = logging.getLogger("pruebas.firmas")
        log.propagate = False
        manejador = logging.StreamHandler(registro)
        manejador.addFilter(cr.FiltroSecretos())
        log.addHandler(manejador)
        firma = bp.firmar(self.cred, "a=1")
        try:
            log.warning("cred %s %r", self.cred, self.cred)
            log.error("pem %s", self.cred._pem)
            log.error("firma %s y %s", firma, urllib.parse.unquote(firma))
            try:
                raise ValueError(f"fallo {self.cred._pem} {firma}")
            except ValueError as e:
                log.exception("con traza")
                traza = cr.formatear_excepcion(e)
        finally:
            log.removeHandler(manejador)
        for texto in (registro.getvalue(), traza):
            self.sin_secretos(texto, firma, urllib.parse.unquote(firma), *self.lineas_pem(self.pem))
        self.assertIn("con traza", registro.getvalue())


# ---------------------------------------------------------------------------
# Cliente y «Probar credenciales» con transporte falso
# ---------------------------------------------------------------------------

class Servidor:
    """Transporte falso: hora, permisos y cuenta. Verifica la firma con la clave PÚBLICA, como
    haría Binance, y responde -1022 si no cuadra. ``fallos`` = lista de respuestas forzadas por
    ruta (se consumen en orden)."""

    HORA = 1_700_000_000_000

    def __init__(self, publica, permisos=None, fallos=None):
        self.publica = publica
        self.permisos = PERMISOS_LECTURA if permisos is None else permisos
        self.fallos = {k: list(v) for k, v in (fallos or {}).items()}
        self.peticiones = []
        self.firmas = []

    def __call__(self, url, cabeceras, timeout, metodo="GET"):
        self.peticiones.append((url, dict(cabeceras)))
        partes = urllib.parse.urlsplit(url)
        forzado = self.fallos.get(partes.path)
        if forzado:
            r = forzado.pop(0)
            if isinstance(r, Exception):
                raise r
            if r is not None:
                return json.dumps(r).encode()
        if partes.path == bp.RUTA_HORA:
            return json.dumps({"serverTime": self.HORA}).encode()
        query, _, firma = partes.query.rpartition("&signature=")
        self.firmas.append(firma)
        if not self._firma_valida(query, firma):
            return json.dumps({"code": -1022, "msg": "Signature for this request is not valid."}).encode()
        datos = self.permisos if partes.path == bp.RUTA_RESTRICCIONES else CUENTA
        return json.dumps(datos).encode()

    def _firma_valida(self, query, firma):
        try:
            cruda = firma_cruda(firma)
            if isinstance(self.publica, ed25519.Ed25519PublicKey):
                self.publica.verify(cruda, query.encode())
            else:
                self.publica.verify(cruda, query.encode(), padding.PKCS1v15(), hashes.SHA256())
            return True
        except Exception:
            return False


def http(codigo, code=None, msg="x"):
    cuerpo = json.dumps({"code": code, "msg": msg}).encode() if code is not None else b""
    return ErrorConsulta(bp._mensaje_http(codigo, cuerpo))


class TestProbarCredenciales(Base):
    def guardar(self, tipo="ed25519"):
        self.priv = nueva_ed25519() if tipo == "ed25519" else nueva_rsa()
        self.pem = pem_de(self.priv)
        cr.guardar_credenciales(self.key, ruta=self.ruta, almacen=self.almacen, tipo=tipo,
                                clave_privada_pem=self.pem)
        cr.olvidar_secretos()  # como en un proceso nuevo: nada registrado aún

    def probar(self, servidor, reloj=lambda: 1_700_000_000.0):
        return bp.probar_credenciales(self.ruta, self.almacen, transporte=servidor,
                                      url_base="http://127.0.0.1:9", reloj=reloj)

    def assert_limpio(self, res, servidor):
        textos = (res.texto(), repr(res), str(res.pasos), res.causa)
        for texto in textos:
            self.sin_secretos(texto, *self.lineas_pem(self.pem))
            for firma in servidor.firmas:
                if firma:
                    self.assertNotIn(firma, texto)
                    self.assertNotIn(urllib.parse.unquote(firma), texto)
            self.assertNotIn("signature=", texto.replace("signature=****", ""))
            self.assertNotIn("balances", texto)  # nunca la respuesta completa

    def test_ok_ed25519_y_rsa(self):
        for tipo in ("ed25519", "rsa"):
            with self.subTest(tipo=tipo):
                self.guardar(tipo)
                s = Servidor(self.priv.public_key())
                res = self.probar(s, reloj=lambda: 1_700_000_000.250)  # equipo 250 ms adelantado
                self.assertTrue(res.ok, res.texto())
                self.assertEqual(res.tipo, tipo)
                self.assertEqual(res.key_enmascarada, "****9876")
                self.assertEqual(res.desfase_ms, -250)
                self.assertTrue(res.solo_lectura)
                self.assertFalse(res.restringida_ip)
                self.assertEqual(res.activos_con_saldo, 2)
                self.assertEqual([p.nombre for p in res.pasos], list(bp.PASOS_PRUEBA))
                rutas = [urllib.parse.urlsplit(u).path for u, _ in s.peticiones]
                self.assertEqual(rutas, [bp.RUTA_HORA, bp.RUTA_RESTRICCIONES, bp.RUTA_CUENTA])
                self.assertNotIn("X-MBX-APIKEY", s.peticiones[0][1])  # la hora es pública
                self.assertIn("omitZeroBalances=true", s.peticiones[2][0])
                # El timestamp firmado ya lleva el desfase corregido.
                ts = int(dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(s.peticiones[1][0]).query))["timestamp"])
                self.assertEqual(ts, Servidor.HORA)
                self.assert_limpio(res, s)
                self.assertIn("✓ todo correcto", res.texto())

    def test_firma_rechazada_1022(self):
        self.guardar()
        s = Servidor(nueva_ed25519().public_key())  # Binance tiene registrada OTRA clave pública
        res = self.probar(s)
        self.assertFalse(res.ok)
        self.assertIn("-1022", res.causa)
        self.assertIn("Firma rechazada", res.causa)
        self.assertEqual([p.ok for p in res.pasos], [True, True, False, None])
        self.assert_limpio(res, s)

    def test_hora_1021_se_resincroniza(self):
        self.guardar()
        error_hora = http(400, -1021, "Timestamp for this request was 1000ms ahead")
        s = Servidor(self.priv.public_key(), fallos={bp.RUTA_RESTRICCIONES: [error_hora]})
        res = self.probar(s)
        self.assertTrue(res.ok, res.texto())
        rutas = [urllib.parse.urlsplit(u).path for u, _ in s.peticiones]
        self.assertEqual(rutas, [bp.RUTA_HORA, bp.RUTA_RESTRICCIONES, bp.RUTA_HORA,
                                 bp.RUTA_RESTRICCIONES, bp.RUTA_CUENTA])

    def test_hora_1021_persistente(self):
        self.guardar()
        error_hora = http(400, -1021, "Timestamp outside recvWindow")
        s = Servidor(self.priv.public_key(), fallos={bp.RUTA_RESTRICCIONES: [error_hora, error_hora]})
        res = self.probar(s)
        self.assertFalse(res.ok)
        self.assertIn("-1021", res.causa)
        self.assertIn("reloj", res.causa)
        self.assert_limpio(res, s)

    def test_errores_http_y_red(self):
        casos = (
            (http(401, -2015, f"Invalid API-key, IP, or permissions {self.key}"), "-2015"),
            (http(401), "401"),
            (http(429, -1003, "Too many requests"), "429"),
            (http(418, -1003, "IP banned"), "418"),
            (ErrorConsulta("Sin conexión o DNS: [Errno 11001] getaddrinfo failed"), "Sin conexión"),
            (ErrorConsulta("Tiempo de espera agotado (8 s)"), "no respondió"),
        )
        for error, esperado in casos:
            with self.subTest(esperado=esperado):
                self.guardar()
                s = Servidor(self.priv.public_key(), fallos={bp.RUTA_RESTRICCIONES: [error]})
                res = self.probar(s)
                self.assertFalse(res.ok)
                self.assertIn(esperado, res.causa)
                self.assertEqual([p.ok for p in res.pasos], [True, True, False, None])
                self.assert_limpio(res, s)

    def test_sin_red_desde_la_hora(self):
        self.guardar()
        s = Servidor(self.priv.public_key(),
                     fallos={bp.RUTA_HORA: [ErrorConsulta("Sin conexión o DNS: caído")]})
        res = self.probar(s)
        self.assertEqual([p.ok for p in res.pasos], [True, False, None, None])
        self.assertIsNone(res.desfase_ms)
        self.assertIn("Sin conexión", res.causa)

    def test_clave_con_permisos_peligrosos(self):
        self.guardar()
        s = Servidor(self.priv.public_key(), permisos=dict(PERMISOS_LECTURA, enableWithdrawals=True))
        res = self.probar(s)
        self.assertFalse(res.ok)
        self.assertIn("RECHAZADA", res.causa)
        self.assertEqual(len(s.peticiones), 2)  # nunca llegó a /api/v3/account
        self.assert_limpio(res, s)

    def test_sin_credenciales_no_usa_la_red(self):
        res = bp.probar_credenciales(self.ruta, self.almacen,
                                     transporte=lambda *a, **k: self.fail("no debe usar la red"))
        self.assertFalse(res.ok)
        self.assertEqual([p.ok for p in res.pasos], [False, None, None, None])
        self.assertIn("no configuradas", res.causa)
        self.assertEqual(res.key_enmascarada, "****")

    def test_transporte_que_devuelve_la_url_firmada_en_el_error(self):
        """Peor caso: el error de red trae la URL con la firma y la key."""
        self.guardar()
        s = Servidor(self.priv.public_key())

        def transporte(url, cabeceras, timeout, metodo="GET"):
            if urllib.parse.urlsplit(url).path == bp.RUTA_RESTRICCIONES:
                s.firmas.append(urllib.parse.urlsplit(url).query.rpartition("&signature=")[2])
                raise ErrorConsulta(f"Error raro con {url} y {cabeceras}")
            return s(url, cabeceras, timeout)

        res = bp.probar_credenciales(self.ruta, self.almacen, transporte=transporte,
                                     url_base="http://127.0.0.1:9", reloj=lambda: 1_700_000_000.0)
        self.assertFalse(res.ok)
        self.assert_limpio(res, s)


# ---------------------------------------------------------------------------
# Script con terminal falsa
# ---------------------------------------------------------------------------

class TestScriptAutogenerada(Base):
    def setUp(self):
        super().setUp()
        self.mod = cargar_script()

    def escribir_pem(self, texto, nombre="clave_privada.pem"):
        ruta = self.dir / nombre
        ruta.write_text(texto, encoding="ascii")
        return ruta

    def ejecutar(self, argv, respuestas):
        respuestas = list(respuestas)
        indicaciones = []

        def pedir(texto):
            indicaciones.append(texto)
            return respuestas.pop(0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            codigo = self.mod.main(list(argv), pedir=pedir, es_terminal=True, ruta=self.ruta,
                                   almacen=self.almacen)
        return codigo, out.getvalue(), indicaciones

    def test_ed25519_guarda_sin_mostrar_nada(self):
        pem = pem_de(nueva_ed25519())
        ruta_pem = self.escribir_pem(pem)
        codigo, salida, indicaciones = self.ejecutar(["--tipo", "ed25519", "--pem", str(ruta_pem)],
                                                     [self.key])
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(indicaciones, ["API Key: "])  # no pide Secret
        self.assertIn("tipo Ed25519 (autogenerada), key ****9876", salida)
        self.assertIn("bórrelo o muévalo", salida)
        self.sin_secretos(salida, *self.lineas_pem(pem), self.almacen.clave.decode())
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        self.assertEqual((c.tipo, c._pem), ("ed25519", pem))

    def test_rsa_con_contrasena(self):
        priv = nueva_rsa()
        ruta_pem = self.escribir_pem(pem_de(priv, b"pass-de-prueba"), "mi_rsa_privada.pem")
        codigo, salida, indicaciones = self.ejecutar(["--tipo", "rsa", "--pem", str(ruta_pem)],
                                                     [self.key, "pass-de-prueba"])
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(len(indicaciones), 2)
        self.assertIn("Contraseña", indicaciones[1])
        self.assertNotIn("pass-de-prueba", salida)
        c = cr.cargar_credenciales(self.ruta, self.almacen)
        priv.public_key().verify(firma_cruda(bp.firmar(c, "q=1")), b"q=1", padding.PKCS1v15(),
                                 hashes.SHA256())

    def test_contrasena_erronea_no_guarda(self):
        ruta_pem = self.escribir_pem(pem_de(nueva_ed25519(), b"buena-123"))
        codigo, salida, _ = self.ejecutar(["--tipo", "ed25519", "--pem", str(ruta_pem)],
                                          [self.key, "mala-456"])
        self.assertEqual(codigo, 1)
        self.assertIn("incorrecta", salida)
        self.assertNotIn("mala-456", salida)
        self.assertFalse(self.ruta.exists())

    def test_contrasena_vacia(self):
        ruta_pem = self.escribir_pem(pem_de(nueva_ed25519(), b"buena-123"))
        codigo, salida, _ = self.ejecutar(["--tipo", "ed25519", "--pem", str(ruta_pem)], [self.key, ""])
        self.assertEqual(codigo, 1)
        self.assertFalse(self.ruta.exists())

    def test_errores_de_uso(self):
        pem = pem_de(nueva_ed25519())
        ruta_pem = self.escribir_pem(pem)
        codigo, salida, ind = self.ejecutar(["--tipo", "ed25519"], [self.key])
        self.assertEqual((codigo, ind), (2, []))
        self.assertIn("--pem", salida)
        codigo, salida, ind = self.ejecutar(["--pem", str(ruta_pem)], [self.key, "x" * 20])
        self.assertEqual((codigo, ind), (2, []))
        codigo, salida, _ = self.ejecutar(["--tipo", "ed25519", "--pem", str(self.dir / "no.pem")], [])
        self.assertEqual(codigo, 1)
        self.assertIn("No existe", salida)
        codigo, salida, _ = self.ejecutar(["--tipo", "rsa", "--pem", str(ruta_pem)], [self.key])
        self.assertEqual(codigo, 1)
        self.assertIn("no es del tipo", salida)
        self.sin_secretos(salida, *self.lineas_pem(pem))
        self.assertFalse(self.ruta.exists())
        basura = self.escribir_pem("hola, esto no es una clave", "basura.pem")
        codigo, salida, _ = self.ejecutar(["--tipo", "ed25519", "--pem", str(basura)], [self.key])
        self.assertEqual(codigo, 1)
        self.assertIn("no es una clave privada PEM", salida)

    def test_cancelar(self):
        ruta_pem = self.escribir_pem(pem_de(nueva_ed25519()))

        def pedir(_):
            raise KeyboardInterrupt
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            codigo = self.mod.main(["--tipo", "ed25519", "--pem", str(ruta_pem)], pedir=pedir,
                                   es_terminal=True, ruta=self.ruta, almacen=self.almacen)
        self.assertEqual(codigo, 130)
        self.assertFalse(self.ruta.exists())

    def test_hmac_conserva_el_flujo(self):
        codigo, salida, ind = self.ejecutar(["--tipo", "hmac"], [self.key, "SECRETO_HMAC_PRUEBA_xyz"])
        self.assertEqual(codigo, 0, salida)
        self.assertEqual(ind, ["API Key: ", "Secret Key: "])
        self.assertNotIn("SECRETO_HMAC_PRUEBA_xyz", salida)


class TestGitignore(unittest.TestCase):
    def test_claves_privadas_ignoradas(self):
        raiz = Path(__file__).resolve().parent.parent
        lineas = (raiz / ".gitignore").read_text(encoding="utf-8").splitlines()
        for patron in ("*.pem", "*.p8", "*.pfx", "*.der", "*ed25519*", "*_rsa*", "bot_config*.json"):
            self.assertIn(patron, lineas)


if __name__ == "__main__":
    unittest.main()
