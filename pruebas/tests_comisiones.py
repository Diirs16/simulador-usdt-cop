"""Pruebas del vigilante de comisiones P2P (``simulador/comisiones.py``). Sin red: transporte falso,
reloj y azar inyectados, base SQLite temporal.

Ejecutar con:  python -m unittest pruebas.tests_comisiones -v  (desde la raíz)
"""

import ast
import copy
from decimal import Decimal as D
import json
from pathlib import Path
import tempfile
import unittest

from simulador import bot_p2p, comisiones as c, motor, movimientos as mv

RAIZ = Path(__file__).resolve().parent.parent
T0 = 1_764_590_400_000
H = c.HORA_MS


class SinAzar:
    """``randint`` siempre 0: sin jitter (para probar los tiempos exactos)."""

    def randint(self, a, b):
        return 0


class Fuente:
    """Transporte falso: devuelve ``respuesta`` (dict, bytes o excepción) y guarda las peticiones."""

    def __init__(self, respuesta=None):
        self.respuesta = c.respuesta_ejemplo() if respuesta is None else respuesta
        self.peticiones = []

    def __call__(self, url, cuerpo, cabeceras, timeout):
        self.peticiones.append((url, cuerpo, dict(cabeceras), timeout))
        r = self.respuesta
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, (bytes, str)) else json.dumps(r).encode()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.reloj = [T0 / 1000]
        self.base = mv.BaseMovimientos(Path(self._tmp.name) / "movimientos.db", reloj=lambda: self.reloj[0])
        self.fuente = Fuente()
        self.v = c.VigilanteComisiones(self.base, self.fuente, reloj=lambda: self.reloj[0], rng=SinAzar())

    def tearDown(self):
        self._tmp.cleanup()

    def avanzar(self, ms):
        self.reloj[0] += ms / 1000

    def ahora(self):
        return int(self.reloj[0] * 1000)


# ---------------------------------------------------------------------------
# Parseo, hash y diferencias
# ---------------------------------------------------------------------------

class TestParseo(unittest.TestCase):
    def test_respuesta_real_de_ejemplo(self):
        snap = c.normalizar(c.respuesta_ejemplo())
        t = snap.tarifas()
        self.assertEqual((t.maker_compra, t.maker_venta), (D("0.0025"), D("0.0025")))
        self.assertEqual((t.taker_compra, t.taker_venta), (D("0"), D("0")))
        self.assertEqual((t.taker_fija_compra_usdt, t.taker_fija_venta_usdt), (D("0.07"), D("0.07")))
        self.assertEqual(t.nivel, 0)
        self.assertEqual(snap.tarifas(area=c.AREA_EXPRES).taker_venta, D("0.002"))
        self.assertEqual(set(snap.activos), {"USDT", "USDC", "BTC"})
        self.assertEqual(t.maker_ciclo_pct, D("0.5"))
        for valor in (t.maker_compra, t.taker_fija_venta_usdt):
            self.assertIsInstance(valor, D)

    def test_respaldo_igual_a_lo_verificado(self):
        r = c.TARIFAS_RESPALDO
        self.assertEqual((r.maker_venta, r.taker_fija_venta_usdt, r.fecha), (D("0.0025"), D("0.07"), "2026-12-01"))
        self.assertIn("p2pFeeRate", r.fuente)

    def test_hash_estable_independiente_del_orden(self):
        a = c.respuesta_ejemplo()
        b = copy.deepcopy(a)
        b["data"]["assetRetList"].reverse()
        for activo in b["data"]["assetRetList"]:
            activo["items"].reverse()
            activo["items"] = [dict(reversed(list(it.items()))) for it in activo["items"]]
        b["data"] = dict(reversed(list(b["data"].items())))
        self.assertEqual(c.normalizar(a).hash, c.normalizar(b).hash)
        self.assertEqual(len(c.normalizar(a).hash), 64)
        # Mismo valor escrito distinto ("0.0025" vs 0.00250) → mismo hash.
        d = copy.deepcopy(a)
        d["data"]["assetRetList"][0]["items"][0]["makerBuyCommissionRate"] = "0.00250"
        self.assertEqual(c.normalizar(a).hash, c.normalizar(d).hash)

    def test_sin_cambios_no_hay_diff(self):
        a = c.normalizar(c.respuesta_ejemplo())
        self.assertEqual(c.diferencias(a, c.normalizar(c.respuesta_ejemplo())), [])
        self.assertEqual(c.diferencias(None, a), [])

    def test_taker_007_a_010(self):
        a = c.normalizar(c.respuesta_ejemplo())
        b = c.normalizar(c.respuesta_ejemplo(taker_fijo="0.10"))
        cambios = c.diferencias(a, b)
        self.assertEqual({(x.activo, x.area, x.campo, x.anterior, x.nuevo) for x in cambios},
                         {("USDT", "p2pZone", "takerMinBuyFee", "0.07", "0.1"),
                          ("USDT", "p2pZone", "takerMinSellFee", "0.07", "0.1")})
        self.assertTrue(all(x.relevante for x in cambios))
        self.assertEqual([x.texto() for x in c.fusionar(cambios)],
                         ["Cambió la comisión de USDT: taker 0,07 → 0,10 USDT"])

    def test_maker_025_a_020(self):
        a = c.normalizar(c.respuesta_ejemplo())
        b = c.normalizar(c.respuesta_ejemplo(maker="0.002"))
        self.assertEqual([x.texto() for x in c.fusionar(c.diferencias(a, b))],
                         ["Cambió la comisión de USDT: maker 0,25 % → 0,20 %"])

    def test_cambio_solo_un_lado_y_otros_activos(self):
        a = c.respuesta_ejemplo()
        b = copy.deepcopy(a)
        b["data"]["assetRetList"][0]["items"][0]["makerSellCommissionRate"] = "0.003"
        b["data"]["assetRetList"][2]["items"][0]["makerBuyCommissionRate"] = "0.001"   # BTC
        b["data"]["assetRetList"].append({"asset": "ETH", "items": [{"area": "p2pZone",
            "makerBuyCommissionRate": "0", "makerSellCommissionRate": "0", "takerBuyCommissionRate": "0",
            "takerSellCommissionRate": "0"}]})
        cambios = c.diferencias(c.normalizar(a), c.normalizar(b))
        self.assertEqual(cambios[0].activo, "USDT")                      # USDT primero
        textos = [x.texto() for x in c.fusionar(cambios)]
        self.assertIn("Cambió la comisión de USDT: maker venta 0,25 % → 0,30 %", textos)
        self.assertIn("Apareció ETH en Sección P2P", textos)

    def test_formato_cambio(self):
        base = c.respuesta_ejemplo()
        sin_lista = copy.deepcopy(base)
        del sin_lista["data"]["assetRetList"]
        sin_usdt = copy.deepcopy(base)
        sin_usdt["data"]["assetRetList"] = sin_usdt["data"]["assetRetList"][1:]
        sin_fijo = copy.deepcopy(base)
        del sin_fijo["data"]["assetRetList"][0]["items"][0]["takerMinSellFee"]
        texto = copy.deepcopy(base)
        texto["data"]["assetRetList"][0]["items"][0]["makerBuyCommissionRate"] = "0,25%"
        sin_nivel = copy.deepcopy(base)
        del sin_nivel["data"]["userLevel"]
        for malo in (sin_lista, sin_usdt, sin_fijo, texto, sin_nivel, [], {"data": []},
                     {"code": "100", "success": False}):
            with self.subTest(malo=str(malo)[:40]):
                with self.assertRaises(c.ErrorFormato) as ctx:
                    c.normalizar(malo)
                self.assertIn("formato de la fuente cambió", str(ctx.exception))
        with self.assertRaises(c.ErrorFormato):
            c.consultar_tarifas(Fuente(b"<html>captcha</html>"))


# ---------------------------------------------------------------------------
# Vigilante: almacenamiento, frecuencia y errores
# ---------------------------------------------------------------------------

class TestVigilante(Base):
    def test_primera_revision_y_sin_cambios(self):
        r = self.v.revisar()
        self.assertEqual(r.estado, c.PRIMERA)
        self.assertIn("maker 0,25 % por lado, taker 0,07 USDT", r.mensaje)
        self.assertEqual(self.base.leer_meta("esquema"), "2")
        self.assertEqual(self.base.leer_meta(c.META_ULTIMA_OK), str(T0))
        self.assertEqual(self.base.leer_meta(c.META_PROXIMA), str(T0 + 6 * H))
        self.avanzar(6 * H)
        r = self.v.revisar()
        self.assertEqual((r.estado, r.cambios), (c.SIN_CAMBIOS, []))
        self.assertEqual(len(self.base.leer_sql("SELECT * FROM comisiones_snapshots")), 1)  # mismo hash
        self.assertEqual(self.v.texto_aviso(), "")
        self.assertEqual(len(self.fuente.peticiones), 2)   # una petición por revisión

    def test_cambio_de_taker_genera_aviso(self):
        self.v.revisar()
        self.avanzar(6 * H)
        self.fuente.respuesta = c.respuesta_ejemplo(taker_fijo="0.10")
        r = self.v.revisar()
        self.assertEqual(r.estado, c.CAMBIOS)
        self.assertEqual(r.mensaje, "Cambió la comisión de USDT: taker 0,07 → 0,10 USDT")
        self.assertEqual(self.v.texto_aviso(), "Cambió la comisión de USDT: taker 0,07 → 0,10 USDT")
        filas = self.base.leer_sql("SELECT * FROM comisiones_cambios")
        self.assertEqual(len(filas), 2)
        self.assertEqual(len(self.base.leer_sql("SELECT * FROM comisiones_snapshots")), 2)
        self.assertEqual(self.v.tarifas_vigentes().taker_fija_venta_usdt, D("0.1"))
        self.v.marcar_vistos()
        self.assertEqual(self.v.texto_aviso(), "")
        self.assertEqual(len(self.v.cambios()), 2)

    def test_sin_red_espera_doble(self):
        self.fuente.respuesta = c.ErrorComisiones("SIN_RED", "Sin conexión (URLError).")
        r = self.v.revisar()
        self.assertEqual(r.estado, c.SIN_RED)
        self.assertEqual(r.proxima_ms, T0 + 12 * H)                # 6 h × 2
        self.assertIsNone(self.base.leer_meta(c.META_ULTIMA_OK))   # la última OK no se mueve
        self.assertEqual(self.base.leer_meta(c.META_ULTIMO_INTENTO), str(T0))
        self.assertFalse(self.v.debe_revisar(T0 + 12 * H - 1))
        self.assertTrue(self.v.debe_revisar(T0 + 12 * H))
        self.assertFalse(self.v.debe_revisar_al_abrir(T0 + 2 * H))  # al abrir también respeta la espera
        self.avanzar(12 * H)
        r = self.v.revisar()
        self.assertEqual(r.proxima_ms, self.ahora() + 24 * H)      # 6 h × 4 = 24 h (tope)
        self.avanzar(24 * H)
        self.assertEqual(self.v.revisar().proxima_ms, self.ahora() + 24 * H)   # nunca más de 24 h
        self.fuente.respuesta = c.respuesta_ejemplo()
        self.avanzar(24 * H)
        self.assertEqual(self.v.revisar().estado, c.PRIMERA)
        self.assertEqual(self.base.leer_meta(c.META_FALLOS), "0")

    def test_429_y_403_paran_24_h(self):
        for i, codigo in enumerate(("HTTP 429", "HTTP 403")):
            with self.subTest(codigo=codigo):
                base = mv.BaseMovimientos(Path(self._tmp.name) / f"limite{i}.db")
                reloj = [T0 / 1000]
                fuente = Fuente(c.ErrorComisiones("LIMITE", f"{codigo}: Binance limitó."))
                v = c.VigilanteComisiones(base, fuente, reloj=lambda: reloj[0], rng=SinAzar())
                r = v.revisar()
                self.assertEqual((r.estado, r.proxima_ms), (c.LIMITE, T0 + 24 * H))
                self.assertEqual(len(fuente.peticiones), 1)
                reloj[0] += 23 * H / 1000
                self.assertFalse(v.debe_revisar())
                self.assertFalse(v.debe_revisar_al_abrir())
                self.assertEqual(v.revisar(manual=True).estado, c.LIMITE)
                self.assertEqual(len(fuente.peticiones), 1)        # no consultó durante la pausa
                self.assertIn("en pausa", v.estado_texto())
                reloj[0] += H / 1000
                self.assertTrue(v.debe_revisar())

    def test_json_invalido_es_formato(self):
        self.fuente.respuesta = b"{no es json"
        r = self.v.revisar()
        self.assertEqual(r.estado, c.FORMATO)
        self.assertIn("formato de la fuente cambió", r.mensaje)
        self.assertNotIn("sin cambios", r.mensaje.lower())

    def test_reloj_dispara_a_las_6_h_y_no_antes(self):
        self.assertTrue(self.v.debe_revisar(T0))            # nunca se revisó
        self.v.revisar()
        self.assertFalse(self.v.debe_revisar(T0 + 6 * H - 1))
        self.assertTrue(self.v.debe_revisar(T0 + 6 * H))
        # Con azar real el jitter queda en ±10 %.
        v = c.VigilanteComisiones(self.base, self.fuente, reloj=lambda: self.reloj[0])
        for _ in range(20):
            self.assertTrue(int(5.4 * H) <= v._con_jitter(6 * H) <= int(6.6 * H))

    def test_intervalo_configurable_y_piso_de_15_min(self):
        self.v.fijar_intervalo_h(1)
        self.v.revisar()
        self.assertEqual(self.base.leer_meta(c.META_PROXIMA), str(T0 + H))
        for malo in (0, 25, "6", 1.5):
            with self.assertRaises(ValueError):
                self.v.fijar_intervalo_h(malo)
        self.base.escribir_meta({c.META_INTERVALO_H: 0})   # valor dañado en la base
        self.assertGreaterEqual(self.v.intervalo_ms(), c.PISO_MS)
        # Aunque la próxima fecha ya pasó, nunca dos revisiones automáticas en menos de 15 min.
        self.base.escribir_meta({c.META_PROXIMA: T0})
        self.assertFalse(self.v.debe_revisar(T0 + 14 * c.MIN_MS))
        self.assertTrue(self.v.debe_revisar(T0 + 15 * c.MIN_MS))
        self.assertFalse(self.v.debe_revisar_al_abrir(T0 + 10 * c.MIN_MS))
        self.assertTrue(self.v.debe_revisar_al_abrir(T0 + 15 * c.MIN_MS))

    def test_revisar_ahora_maximo_cada_5_min(self):
        self.assertTrue(self.v.revisar(manual=True).ok)
        self.avanzar(4 * c.MIN_MS)
        r = self.v.revisar(manual=True)
        self.assertEqual(r.estado, c.ESPERA)
        self.assertIn("cada 5 min", r.mensaje)
        self.assertEqual(len(self.fuente.peticiones), 1)
        self.avanzar(c.MIN_MS)
        self.assertTrue(self.v.revisar(manual=True).ok)

    def test_ningun_dato_del_usuario_en_la_peticion(self):
        self.v.revisar()
        url, cuerpo, cabeceras, timeout = self.fuente.peticiones[0]
        self.assertEqual(url, "https://www.binance.com/bapi/c2c/v1/friendly/c2c/commission-rate/overview")
        self.assertEqual(json.loads(cuerpo), {"fiat": "COP"})
        self.assertEqual(set(cabeceras), {"Content-Type", "Accept", "User-Agent"})
        self.assertNotIn("Cookie", cabeceras)
        self.assertNotIn("X-MBX-APIKEY", cabeceras)
        self.assertEqual(timeout, 8)

    def test_tarifas_vigentes_alimentan_bot_y_maker(self):
        self.assertEqual(self.v.tarifas_vigentes(), c.TARIFAS_RESPALDO)     # sin snapshot: respaldo
        self.fuente.respuesta = c.respuesta_ejemplo(maker="0.002")
        self.v.revisar()
        t = self.v.tarifas_vigentes()
        self.assertEqual(t.maker_venta, D("0.002"))
        self.assertIn("p2pFeeRate", t.fuente)
        cfg = bot_p2p.ConfigBot(referencia=bot_p2p.REF_FIJA, precio_ref=D("3463"))
        self.assertEqual(bot_p2p.comisiones_efectivas(cfg, t, D("3463"))[:2], (D("0.002"), D("0.002")))
        self.assertEqual(c.fmt_num(t.maker_ciclo_pct, 0), "0,4")
        self.assertEqual(c.fmt_num(c.TARIFAS_RESPALDO.maker_ciclo_pct, 0), "0,5")
        self.assertEqual(motor.calcular_maker(200, 3500, 3200).comision_pct, 0.5)

    def test_comision_observada(self):
        movs = []
        for i, (rol, com) in enumerate((("MAKER", "0.2"), ("MAKER", "0.2"), ("TAKER", "0.07"))):
            movs += mv.normalizar_p2p({"orderNumber": str(i), "tradeType": "SELL", "asset": "USDT", "fiat": "COP",
                                       "amount": "100", "totalPrice": "350000", "unitPrice": "3500",
                                       "orderStatus": "COMPLETED", "createTime": T0 - i, "commission": com,
                                       "advertisementRole": rol, "counterPartNickName": "Persona"})
        self.base.guardar(movs)
        texto = self.v.texto_comision_observada()
        self.assertIn("maker observado 0,20 % (pública 0,25 %) en 2 orden(es)", texto)
        self.assertIn("taker observado 0,07 USDT", texto)
        self.assertNotIn("Persona", texto)
        vacia = c.VigilanteComisiones(mv.BaseMovimientos(Path(self._tmp.name) / "otra.db"))
        self.assertIn("Sin órdenes", vacia.texto_comision_observada())

    def test_sin_floats(self):
        arbol = ast.parse((RAIZ / "simulador" / "comisiones.py").read_text(encoding="utf-8"))
        self.assertEqual([n.lineno for n in ast.walk(arbol)
                          if isinstance(n, ast.Constant) and isinstance(n.value, float)], [])
        self.assertEqual([n.lineno for n in ast.walk(arbol) if isinstance(n, ast.Name) and n.id == "float"], [])


if __name__ == "__main__":
    unittest.main()
