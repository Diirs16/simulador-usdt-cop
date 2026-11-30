"""Pruebas de «Mi cuenta y movimientos» (sin red): normalización, comisiones, SQLite idempotente,
ventanas/paginación, errores, seguridad de la clave y exportación.

Ejecutar: ``python -m unittest pruebas.tests_movimientos -v``
"""

from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile

from simulador import binance_privado as bp, credenciales as cr, movimientos as mv
from simulador.api import ErrorConsulta
from simulador.binance_simulado import DIA_MS, PERMISOS_LECTURA, TransporteSimulado

AHORA = 1_796_000_000_000  # 2026-11-30 aprox.
KEY = "pruebaKEY" + "k1" * 27 + "x"
SECRET = "pruebaSECRET" + "s2" * 26


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.base = mv.BaseMovimientos(self.dir / "datos" / "movimientos.db", reloj=lambda: AHORA / 1000)

    def tearDown(self):
        self._tmp.cleanup()
        cr.olvidar_secretos()

    def cliente(self, transporte):
        return bp.ClienteBinanceSoloLectura(cr.Credenciales(KEY, SECRET), transporte,
                                            url_base="http://127.0.0.1:9", reloj=lambda: AHORA / 1000)

    def sincronizar(self, transporte, **kw):
        opciones = dict(ahora_ms=AHORA, pausa=0, pausa_pesada=0, dormir=lambda _s: None)
        opciones.update(kw)
        return mv.Sincronizador(self.cliente(transporte), self.base, **opciones).ejecutar()


# ---------------------------------------------------------------------------
# Normalización y comisiones
# ---------------------------------------------------------------------------

class TestNormalizacion(unittest.TestCase):
    def test_deposito_entrada_sin_comision(self):
        (m,) = mv.normalizar_deposito({"id": "d1", "amount": "100.5", "coin": "usdt", "network": "TRX",
                                       "status": 1, "txId": "0x1", "insertTime": AHORA, "transferType": 0})
        self.assertEqual((m.direccion, m.categoria, m.activo, m.uid), ("ENTRADA", "Depósito", "USDT", "deposito:d1"))
        self.assertEqual((m.monto_bruto, m.comision, m.monto_neto), (Decimal("100.5"), 0, Decimal("100.5")))
        self.assertTrue(m.cuenta_en_totales and m.estado_final)

    def test_deposito_pendiente_e_interno(self):
        (m,) = mv.normalizar_deposito({"id": "d2", "amount": "5", "coin": "USDT", "status": 0,
                                       "insertTime": AHORA, "transferType": 1})
        self.assertEqual(m.categoria, "Depósito interno")
        self.assertFalse(m.cuenta_en_totales or m.estado_final)

    def test_retiro_suma_costo_de_red(self):
        (m,) = mv.normalizar_retiro({"id": "r1", "amount": "49", "transactionFee": "1", "coin": "USDT",
                                     "network": "TRX", "status": 6, "applyTime": "2026-11-29 16:08:00"})
        self.assertEqual((m.direccion, m.monto_bruto, m.comision, m.moneda_comision, m.monto_neto),
                         ("SALIDA", Decimal(49), Decimal(1), "USDT", Decimal(50)))
        self.assertEqual(m.fecha_texto, "2026-11-29 11:08:00")  # UTC → hora de Colombia

    def test_retiro_cancelado_no_suma(self):
        (m,) = mv.normalizar_retiro({"id": "r2", "amount": "1", "transactionFee": "0", "coin": "USDT",
                                     "status": 1, "applyTime": "2026-11-29 16:08:00"})
        self.assertEqual(m.estado, "Cancelado")
        self.assertFalse(m.cuenta_en_totales)

    def test_p2p_compra_y_venta(self):
        (c,) = mv.normalizar_p2p({"orderNumber": "1", "tradeType": "BUY", "asset": "USDT", "fiat": "COP",
                                  "amount": "200", "totalPrice": "700000", "unitPrice": "3500",
                                  "orderStatus": "COMPLETED", "createTime": AHORA, "commission": "0",
                                  "takerCommission": "0.2", "advertisementRole": "TAKER",
                                  "counterPartNickName": "  Vende\ndor  "})
        self.assertEqual((c.direccion, c.categoria, c.par, c.rol, c.contraparte),
                         ("ENTRADA", "P2P Compra", "USDT/COP", "TAKER", "Vende dor"))
        self.assertEqual((c.comision, c.monto_neto, c.monto_contra), (Decimal("0.2"), Decimal("199.8"), 700000))
        (v,) = mv.normalizar_p2p({"orderNumber": "2", "tradeType": "SELL", "asset": "USDT", "fiat": "COP",
                                  "amount": "100", "orderStatus": "COMPLETED", "createTime": AHORA,
                                  "commission": "0.25"})
        self.assertEqual((v.direccion, v.monto_neto, v.precio), ("SALIDA", Decimal("100.25"), None))

    def test_spot_compra_comision_en_base(self):
        base, quote = mv.normalizar_trade({"id": 7, "price": "60000", "qty": "0.001", "quoteQty": "60",
                                           "commission": "0.000001", "commissionAsset": "BTC",
                                           "time": AHORA, "isBuyer": True, "isMaker": True},
                                          "BTCUSDT", "BTC", "USDT")
        self.assertEqual((base.direccion, base.activo, base.monto_neto), ("ENTRADA", "BTC", Decimal("0.000999")))
        self.assertEqual((quote.direccion, quote.activo, quote.comision, quote.monto_neto),
                         ("SALIDA", "USDT", 0, Decimal(60)))
        self.assertEqual((base.uid, base.rol), ("spot:BTCUSDT:7:base", "MAKER"))

    def test_spot_venta_comision_en_bnb_queda_aparte(self):
        base, quote = mv.normalizar_trade({"id": 8, "price": "600", "qty": "1", "quoteQty": "600",
                                           "commission": "0.001", "commissionAsset": "BNB",
                                           "time": AHORA, "isBuyer": False, "isMaker": False},
                                          "ETHUSDT", "ETH", "USDT")
        self.assertEqual((base.direccion, base.monto_neto, base.comision), ("SALIDA", 1, 0))
        # La comisión en BNB va a la pierna que entra (USDT) sin alterar su neto.
        self.assertEqual((quote.direccion, quote.comision, quote.moneda_comision, quote.monto_neto),
                         ("ENTRADA", Decimal("0.001"), "BNB", Decimal(600)))
        t = mv.calcular_totales([base, quote])
        self.assertEqual(t.comisiones, {"BNB": Decimal("0.001")})

    def test_convert_dos_piernas(self):
        sale, entra = mv.normalizar_convert({"orderId": 9, "orderStatus": "SUCCESS", "fromAsset": "USDT",
                                             "fromAmount": "10", "toAsset": "BNB", "toAmount": "0.02",
                                             "ratio": "0.002", "createTime": AHORA})
        self.assertEqual((sale.direccion, sale.activo, entra.direccion, entra.activo),
                         ("SALIDA", "USDT", "ENTRADA", "BNB"))
        self.assertEqual((sale.uid, entra.uid), ("convert:9:from", "convert:9:to"))

    def test_pay_por_signo_sin_datos_personales(self):
        (m,) = mv.normalizar_pay({"transactionId": "p", "orderType": "C2C", "transactionTime": AHORA,
                                  "amount": "-5", "currency": "USDT",
                                  "receiverInfo": {"name": "Amigo", "email": "a@b.co", "binanceId": 1}})
        self.assertEqual((m.direccion, m.monto_bruto, m.contraparte), ("SALIDA", Decimal(5), "Amigo"))
        self.assertNotIn("a@b.co", repr(m))

    def test_transferencia_interna_no_suma(self):
        (m,) = mv.normalizar_transferencia({"tranId": 1, "asset": "USDT", "amount": "20",
                                            "type": "MAIN_FUNDING", "status": "CONFIRMED", "timestamp": AHORA})
        self.assertEqual((m.direccion, m.par), ("INTERNO", "Spot → Fondos"))
        self.assertFalse(m.cuenta_en_totales)

    def test_registros_raros_se_omiten(self):
        movs, omitidos = mv.normalizar_lista(
            [{"id": "ok", "amount": "1", "coin": "USDT", "status": 1, "insertTime": AHORA},
             {"id": "x", "amount": "NaN", "coin": "USDT", "status": 1, "insertTime": AHORA},
             {"id": "y", "amount": "1", "coin": None, "status": 1, "insertTime": AHORA},
             {"id": "z", "amount": "-1", "coin": "USDT", "status": 1, "insertTime": AHORA},
             {"id": "w", "amount": "1", "coin": "USDT", "status": 1}],
            mv.normalizar_deposito)
        self.assertEqual((len(movs), omitidos), (1, 4))

    def test_formatos(self):
        self.assertEqual(mv.fmt_monto(Decimal("1234567.891")), "1.234.567,891")
        self.assertEqual(mv.fmt_monto(Decimal("0.000000014")), "0,00000001")
        self.assertEqual(mv.fmt_monto(Decimal("-2.50"), 2), "-2,5")
        self.assertEqual(mv.dec_txt(Decimal("1E+2")), "100")
        self.assertEqual(mv.dec_txt(Decimal("12.500")), "12.5")
        self.assertEqual(mv.fecha_a_ms("2026-11-30"), 1_796_014_800_000)  # 00:00 COT = 05:00 UTC
        with self.assertRaises(ValueError):
            mv.fecha_a_ms("30/11/2026")

    def test_ventanas_cubren_todo_sin_pasar_el_maximo(self):
        v = list(mv._ventanas(0, 200 * DIA_MS, 30))
        self.assertEqual(v[0][0], 0)
        self.assertEqual(v[-1][1], 200 * DIA_MS)
        for (a, b), (c, _) in zip(v, v[1:]):
            self.assertEqual(c, b + 1)
        self.assertTrue(all(b - a < 30 * DIA_MS for a, b in v))


# ---------------------------------------------------------------------------
# Base SQLite
# ---------------------------------------------------------------------------

class TestBase(Base):
    def test_leer_sin_base_no_crea_archivos(self):
        self.assertEqual(self.base.consultar(), [])
        self.assertEqual(self.base.leer_saldos(), ([], None))
        self.assertFalse(self.base.ruta.parent.exists())

    def test_idempotente_y_actualiza_pendientes(self):
        dep = {"id": "d", "amount": "5", "coin": "USDT", "status": 0, "insertTime": AHORA}
        self.assertEqual(self.base.guardar(mv.normalizar_deposito(dep)), (1, 0))
        self.assertEqual(self.base.guardar(mv.normalizar_deposito(dep)), (0, 0))
        self.assertEqual(self.base.guardar(mv.normalizar_deposito({**dep, "status": 1})), (0, 1))
        (m,) = self.base.consultar()
        self.assertEqual((m.estado, m.cuenta_en_totales, self.base.contar()), ("Completado", True, 1))

    def test_filtros(self):
        movs = (mv.normalizar_deposito({"id": "a", "amount": "1", "coin": "USDT", "status": 1,
                                        "insertTime": AHORA - 5 * DIA_MS})
                + mv.normalizar_p2p({"orderNumber": "b", "tradeType": "SELL", "asset": "USDT", "fiat": "COP",
                                     "amount": "2", "orderStatus": "COMPLETED", "createTime": AHORA})
                + mv.normalizar_deposito({"id": "c", "amount": "1", "coin": "BTC", "status": 1,
                                          "insertTime": AHORA}))
        self.base.guardar(movs)
        self.assertEqual(len(self.base.consultar(mv.Filtro(direccion="ENTRADA"))), 2)
        self.assertEqual(len(self.base.consultar(mv.Filtro(categoria="P2P Venta"))), 1)
        self.assertEqual(len(self.base.consultar(mv.Filtro(activo="BTC"))), 1)
        self.assertEqual(len(self.base.consultar(mv.Filtro(desde_ms=AHORA - DIA_MS))), 2)
        self.assertEqual([m.id_ref for m in self.base.consultar(mv.Filtro(hasta_ms=AHORA - DIA_MS))], ["a"])
        self.assertEqual(self.base.opciones(), (["Depósito", "P2P Venta"], ["BTC", "USDT"]))

    def test_respaldo_conserva_los_ultimos(self):
        self.base.guardar(mv.normalizar_deposito({"id": "a", "amount": "1", "coin": "USDT", "status": 1,
                                                  "insertTime": AHORA}))
        for i in range(7):
            self.base._reloj = lambda i=i: AHORA / 1000 + i
            self.base.respaldar(maximo=3)
        self.assertEqual(len(list((self.base.ruta.parent / "respaldos").glob("*.db"))), 3)


# ---------------------------------------------------------------------------
# Sincronización completa con Binance simulado
# ---------------------------------------------------------------------------

class TestSincronizacion(Base):
    def test_sincroniza_todo_y_totales(self):
        t = TransporteSimulado(AHORA)
        r = self.sincronizar(t)
        self.assertTrue(r.ok, r.mensaje)
        self.assertEqual((r.nuevos, r.omitidos, r.avisos), (12, 0, []))
        tot = mv.calcular_totales(self.base.consultar())
        self.assertEqual(tot.entradas, {"USDT": Decimal("299.8"), "BTC": Decimal("0.000999"),
                                        "BNB": Decimal("0.02")})
        self.assertEqual(tot.salidas, {"USDT": Decimal("225.25")})
        self.assertEqual(tot.comisiones, {"USDT": Decimal("1.45"), "BTC": Decimal("0.000001")})
        self.assertEqual((tot.cop_pagados_p2p, tot.cop_recibidos_p2p), (700000, 355000))
        saldos, _ = self.base.leer_saldos()
        fondos = next(s for s in saldos if s.billetera == "FONDOS")
        self.assertEqual((fondos.libre, fondos.bloqueado), (Decimal("320.75"), Decimal(10)))
        # Primero los permisos; el único POST es el de saldos de Fondos.
        self.assertEqual(t.peticiones[0][1], bp.RUTA_RESTRICCIONES)
        self.assertEqual({r[1] for r in t.peticiones if r[0] == "POST"}, {bp.RUTA_FONDOS})
        self.assertTrue({r[1] for r in t.peticiones} <= bp.RUTAS_GET_LECTURA | bp.RUTAS_POST_LECTURA)

    def test_resincronizar_no_duplica_y_es_incremental(self):
        self.sincronizar(TransporteSimulado(AHORA))
        t2 = TransporteSimulado(AHORA + DIA_MS)
        r = self.sincronizar(t2, ahora_ms=AHORA + DIA_MS)
        self.assertEqual((r.nuevos, self.base.contar()), (0, 12))
        # La segunda vez solo consulta desde el último corte (menos 3 días), no los 12 meses.
        p2p = [p for _, ruta, p in t2.peticiones if ruta == bp.RUTA_P2P]
        self.assertEqual(len(p2p), 2)
        self.assertGreaterEqual(int(p2p[0]["startTimestamp"]), AHORA - 3 * DIA_MS - 1)
        trades = [p for _, ruta, p in t2.peticiones if ruta == bp.RUTA_MIS_TRADES and p["symbol"] == "BTCUSDT"]
        self.assertEqual(trades[0]["fromId"], "2")  # continúa después del último id guardado

    def test_ventanas_respetan_limites_de_binance(self):
        t = TransporteSimulado(AHORA)
        self.sincronizar(t)  # el simulado lanza si una ventana pasa de 90/30 días
        for _, ruta, p in t.peticiones:
            if ruta in (bp.RUTA_DEPOSITOS, bp.RUTA_RETIROS):
                self.assertLess(int(p["endTime"]) - int(p["startTime"]), 90 * DIA_MS)
            if ruta == bp.RUTA_P2P:
                self.assertLess(int(p["endTimestamp"]) - int(p["startTimestamp"]), 30 * DIA_MS)
            if ruta == bp.RUTA_TRANSFERENCIAS:
                self.assertGreater(int(p["startTime"]), AHORA - 180 * DIA_MS)

    def test_pendiente_que_se_completa_se_actualiza(self):
        self.sincronizar(TransporteSimulado(AHORA))
        t = TransporteSimulado(AHORA)
        t.depositos[1]["status"] = 1
        r = self.sincronizar(t)
        self.assertEqual((r.nuevos, r.actualizados), (0, 1))
        self.assertEqual(mv.calcular_totales(self.base.consultar()).entradas["USDT"], Decimal("349.8"))

    def test_paginacion_p2p(self):
        t = TransporteSimulado(AHORA)
        t.p2p["BUY"] = [{**t.p2p["BUY"][0], "orderNumber": f"N{i}", "createTime": AHORA - i * 1000}
                        for i in range(250)]
        r = self.sincronizar(t)
        self.assertTrue(r.ok, r.mensaje)
        self.assertEqual(len(self.base.consultar(mv.Filtro(categoria="P2P Compra"))), 250)

    def test_pay_parte_la_ventana_si_llega_al_maximo(self):
        t = TransporteSimulado(AHORA)
        t.pay = [{**t.pay[0], "transactionId": f"T{i}", "transactionTime": AHORA - 4 * DIA_MS + i * 60_000,
                  "amount": "1"} for i in range(150)]
        original = t._cuerpo

        def con_limite(metodo, ruta, p):  # Binance Pay devuelve como máximo «limit» filas
            d = original(metodo, ruta, p)
            if ruta == bp.RUTA_PAY:
                d["data"] = d["data"][:int(p["limit"])]
            return d
        t._cuerpo = con_limite
        self.sincronizar(t)
        self.assertEqual(len(self.base.consultar(mv.Filtro(categoria="Pay recibido"))), 150)

    def test_cancelar_conserva_lo_guardado(self):
        cancelar = threading.Event()
        vistas = []

        def progreso(texto, _f):
            vistas.append(texto)
            if texto.startswith("Retiros"):
                cancelar.set()
        r = self.sincronizar(TransporteSimulado(AHORA), progreso=progreso, cancelar=cancelar)
        self.assertTrue(r.cancelado)
        self.assertFalse(r.ok)
        self.assertEqual(self.base.contar(), 2)  # los depósitos ya se habían guardado
        self.assertIsNotNone(self.base.cursor("deposito"))


# ---------------------------------------------------------------------------
# Errores (nunca lanzan hacia la interfaz)
# ---------------------------------------------------------------------------

class TestErrores(Base):
    def test_sin_conexion(self):
        r = self.sincronizar(TransporteSimulado(AHORA, fallar=ErrorConsulta("Sin conexión o DNS: x")))
        self.assertFalse(r.ok)
        self.assertIn("Sin conexión", r.mensaje)
        self.assertEqual(self.base.contar(), 0)

    def test_clave_invalida(self):
        error = ErrorConsulta(bp._mensaje_http(401, b'{"code":-2015,"msg":"Invalid API-key, IP, or permissions"}'))
        r = self.sincronizar(TransporteSimulado(AHORA, fallar=error))
        self.assertFalse(r.ok)
        self.assertIn("HTTP 401", r.mensaje)

    def test_respuesta_vacia(self):
        r = self.sincronizar(TransporteSimulado(AHORA, vacio=True))
        self.assertTrue(r.ok, r.mensaje)
        self.assertEqual((r.nuevos, self.base.contar()), (0, 0))

    def test_json_invalido_en_una_fuente_solo_la_omite(self):
        def roto(url, cab, timeout, metodo="GET"):
            if bp.RUTA_CONVERT in url:
                return b"<html>verificacion</html>"
            return TransporteSimulado(AHORA)(url, cab, timeout, metodo)
        r = self.sincronizar(roto)
        self.assertTrue(r.ok, r.mensaje)
        self.assertEqual(len(r.avisos), 1)
        self.assertIn("Convert", r.avisos[0])
        self.assertEqual(self.base.contar(), 10)  # todo menos las dos piernas de Convert

    def test_limite_429_detiene_y_conserva(self):
        error = ErrorConsulta(bp._mensaje_http(429, b'{"code":-1003,"msg":"Too many requests"}', "60"))
        t = TransporteSimulado(AHORA, fallar=error, rutas_falla={bp.RUTA_P2P})
        r = self.sincronizar(t)
        self.assertFalse(r.ok)
        self.assertIn("espere 60 s", r.mensaje)
        self.assertEqual(self.base.contar(), 3)  # depósitos y retiros ya guardados
        self.assertFalse(any(ruta == bp.RUTA_CONVERT for _, ruta, _ in t.peticiones))

    def test_timeout_reintenta(self):
        intentos = []
        normal = TransporteSimulado(AHORA)

        def lento(url, cab, timeout, metodo="GET"):
            if bp.RUTA_RETIROS in url and len(intentos) < 2:
                intentos.append(1)
                raise ErrorConsulta("Tiempo de espera agotado (8 s)")
            return normal(url, cab, timeout, metodo)
        esperas = []
        r = self.sincronizar(lento, dormir=esperas.append)
        self.assertTrue(r.ok, r.mensaje)
        self.assertEqual(r.avisos, [])
        self.assertEqual(esperas, [1, 3])

    def test_simbolo_inexistente_no_es_aviso(self):
        r = self.sincronizar(TransporteSimulado(AHORA))  # XYZUSDT no existe en el simulado
        self.assertEqual(r.avisos, [])

    def test_clave_con_retiro_no_consulta_nada(self):
        t = TransporteSimulado(AHORA, permisos={**PERMISOS_LECTURA, "enableWithdrawals": True})
        r = self.sincronizar(t)
        self.assertFalse(r.ok)
        self.assertIn("RECHAZADA", r.mensaje)
        self.assertEqual([p[1] for p in t.peticiones], [bp.RUTA_RESTRICCIONES])
        self.assertFalse(self.base.existe())

    def test_sin_credenciales(self):
        r = mv.sincronizar_configuracion(base=self.base, ruta_cred=self.dir / "no.enc",
                                         almacen=cr.AlmacenMemoria())
        self.assertFalse(r.ok)
        self.assertIn("no configuradas", r.mensaje)


# ---------------------------------------------------------------------------
# Seguridad y exportación
# ---------------------------------------------------------------------------

class TestSeguridadYExportacion(Base):
    def test_rutas_fuera_de_la_lista_blanca_no_se_firman(self):
        t = TransporteSimulado(AHORA)
        c = self.cliente(t)
        with self.assertRaises(ValueError):
            c._post_firmado("/sapi/v1/capital/withdraw/apply", {"coin": "USDT"})
        with self.assertRaises(ValueError):
            c._get_firmado("/sapi/v1/asset/dust")
        with self.assertRaises(ValueError):
            c._post_firmado(bp.RUTA_CUENTA)
        self.assertEqual(t.peticiones, [])

    def test_ni_base_ni_exportes_ni_mensajes_tienen_la_clave(self):
        almacen = cr.AlmacenMemoria()
        ruta_cred = self.dir / "binance.enc"
        cr.guardar_credenciales(KEY, SECRET, ruta_cred, almacen)
        avisos = []
        r = mv.sincronizar_configuracion(base=self.base, ruta_cred=ruta_cred, almacen=almacen,
                                         transporte=TransporteSimulado(AHORA), url_base="http://127.0.0.1:9",
                                         ahora_ms=AHORA, pausa=0, pausa_pesada=0,
                                         progreso=lambda t, _f: avisos.append(t))
        self.assertTrue(r.ok, r.mensaje)
        movs = self.base.consultar()
        mv.exportar_csv(self.dir / "m.csv", movs)
        mv.exportar_xlsx(self.dir / "m.xlsx", movs)
        textos = [r.mensaje, *avisos, *r.avisos]
        for ruta in self.dir.rglob("*"):
            if ruta.is_file() and ruta.suffix != ".enc":
                datos = ruta.read_bytes()
                if ruta.suffix == ".xlsx":
                    with zipfile.ZipFile(ruta) as z:
                        datos = b"".join(z.read(n) for n in z.namelist())
                for secreto in (KEY, SECRET):
                    self.assertNotIn(secreto.encode(), datos, ruta.name)
        for t in textos:
            self.assertNotIn(KEY, t)
            self.assertNotIn(SECRET, t)
        # Tampoco se guardan direcciones ni correos de la contraparte.
        crudo = b"".join(p.read_bytes() for p in (self.base.ruta.parent).glob("movimientos.db*"))
        for dato in (b"Tdireccion", b"amigo@example.com"):
            self.assertNotIn(dato, crudo)

    def test_error_con_la_clave_se_sanitiza(self):
        def filtra(url, cab, timeout, metodo="GET"):
            raise ErrorConsulta(f"fallo con {cab['X-MBX-APIKEY']} en {url}")
        r = self.sincronizar(filtra)
        self.assertFalse(r.ok)
        self.assertNotIn(KEY, r.mensaje)
        self.assertNotIn("signature=", r.mensaje.replace("signature=****", ""))

    def test_csv_y_xlsx(self):
        self.sincronizar(TransporteSimulado(AHORA))
        movs = self.base.consultar()
        mv.exportar_csv(self.dir / "m.csv", movs)
        lineas = (self.dir / "m.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(lineas), 13)
        self.assertTrue(lineas[0].startswith("Fecha (hora Colombia);Dirección;Tipo"))
        self.assertTrue(any(";49;1;USDT;50;" in l for l in lineas), lineas)
        mv.exportar_xlsx(self.dir / "m.xlsx", movs)
        with zipfile.ZipFile(self.dir / "m.xlsx") as z:
            self.assertIn("[Content_Types].xml", z.namelist())
            hoja = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertEqual(hoja.count("<row "), 13)
        self.assertIn("<v>100.25</v>", hoja)       # número, no texto
        self.assertIn("P2P Venta", hoja)

    def test_carpeta_de_datos_configurable(self):
        anterior = os.environ.get(mv.VAR_DIR_DATOS)
        os.environ[mv.VAR_DIR_DATOS] = str(self.dir / "otra")
        try:
            self.assertEqual(mv.ruta_defecto(), self.dir / "otra" / "movimientos.db")
        finally:
            if anterior is None:
                os.environ.pop(mv.VAR_DIR_DATOS, None)
            else:
                os.environ[mv.VAR_DIR_DATOS] = anterior

    def test_por_defecto_junto_a_los_secretos_y_fuera_del_proyecto(self):
        anterior = os.environ.pop(mv.VAR_DIR_DATOS, None)
        try:
            ruta = mv.ruta_defecto()
        finally:
            if anterior is not None:
                os.environ[mv.VAR_DIR_DATOS] = anterior
        self.assertEqual(ruta.parent.parent, cr.carpeta_defecto().parent)
        self.assertNotIn(str(Path(__file__).resolve().parents[1]), str(ruta))


if __name__ == "__main__":
    unittest.main()
