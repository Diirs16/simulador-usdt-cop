"""Pruebas del reporte por rango (``simulador/reporte.py``) y del Libro Contable con su
enriquecimiento (``simulador/libro.py``). Sin red: órdenes armadas aquí, clientes falsos y una base
SQLite temporal.

Ejecutar con:  python -m unittest pruebas.tests_reporte_libro -v  (desde la raíz)
"""

import csv
from decimal import Decimal as D
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

from simulador import credenciales as cr, libro as lb, movimientos as mv, reporte as rp
from simulador.api import ErrorConsulta
from simulador.binance_simulado import TransporteSimulado

from .tests_movimientos import AHORA, KEY, SECRET

DIA = "2026-11-15"
INICIO = mv.fecha_a_ms(DIA)
FIN = mv.fecha_a_ms(DIA, fin_del_dia=True)


def orden(numero, tipo, monto, precio, comision, ms, estado="COMPLETED", fiat="COP", apodo="Rival", rol="MAKER",
          **extra):
    total = (D(monto) * D(precio)).quantize(D("1"))
    d = {"orderNumber": str(numero), "tradeType": tipo, "asset": "USDT", "fiat": fiat, "amount": str(monto),
         "unitPrice": str(precio), "totalPrice": str(total), "orderStatus": estado, "createTime": ms,
         "commission": str(comision), "counterPartNickName": apodo, "advertisementRole": rol}
    d.update(extra)
    return mv.normalizar_p2p(d)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.base = mv.BaseMovimientos(self.dir / "movimientos.db", reloj=lambda: AHORA / 1000)

    def tearDown(self):
        self._tmp.cleanup()
        cr.olvidar_secretos()

    def mixto(self):
        movs = []
        movs += orden(1, "BUY", "100", "3500", "0.25", INICIO)                       # maker 0,25 %
        movs += orden(2, "BUY", "50", "3480", "0.07", INICIO + 3_600_000, rol="TAKER")  # taker fijo
        movs += orden(3, "SELL", "120", "3550", "0.3", FIN)                         # justo al final del día
        movs += orden(4, "SELL", "10", "3600", "0", INICIO + 1000, estado="CANCELLED")
        movs += orden(5, "BUY", "10", "3300", "0", INICIO - 1)                       # día anterior
        movs += orden(6, "BUY", "10", "40", "0", INICIO + 2000, fiat="VES")         # otro par
        movs += orden(7, "SELL", "10", "3600", "0", FIN + 1)                         # día siguiente
        self.base.guardar(movs)


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

class TestReporte(Base):
    def test_mixto_cuadre_a_mano(self):
        self.mixto()
        r = rp.generar(self.base, DIA, DIA)
        self.assertEqual((r.n_ordenes, r.n_compras, r.n_ventas), (3, 2, 1))
        self.assertEqual((r.usdt_comprado, r.usdt_vendido), (D("150"), D("120")))
        self.assertEqual((r.comision_compras, r.comision_ventas, r.comision_total), (D("0.32"), D("0.3"), D("0.62")))
        self.assertEqual((r.usdt_neto_comprado, r.usdt_neto_vendido), (D("149.68"), D("120.3")))
        self.assertEqual((r.cop_pagado, r.cop_recibido), (D("524000"), D("426000")))
        self.assertEqual(r.balance_cop, D("-98000"))                # flujo de caja, no ganancia
        self.assertEqual(r.tasa_compra, D("524000") / D("150"))     # ponderada, no promedio simple
        self.assertEqual(r.tasa_venta, D("3550"))
        self.assertEqual(r.inventario_usdt, D("29.38"))
        self.assertEqual(r.spread_pct.quantize(D("0.000001")), D("0.016221"))
        v = D("120.3")
        esperado = (D("3550") - D("524000") / D("150")) * v / D("3550") - D("0.62")
        self.assertEqual(r.ganancia_usdt, esperado)
        self.assertEqual(r.ganancia_usdt.quantize(D("0.0001")), D("1.3003"))
        nombres = [n for n, _, _ in r.filas()]
        self.assertIn("Balance en COP", nombres)
        self.assertIn("flujo de caja", dict((n, nota) for n, _, nota in r.filas())["Balance en COP"])
        self.assertIn("mín(", rp.FORMULA_GANANCIA)
        for _, valor, _ in r.filas():
            self.assertNotIsInstance(valor, float)

    def test_bordes_del_rango(self):
        self.mixto()
        self.assertEqual(rp.generar(self.base, INICIO, FIN).n_ordenes, 3)
        self.assertEqual(rp.generar(self.base, "2026-11-14", "2026-11-14").n_ordenes, 1)   # la de las 23:59:59.999
        self.assertEqual(rp.generar(self.base, "2026-11-16", "2026-11-16").n_ordenes, 1)
        with self.assertRaises(ValueError):
            rp.generar(self.base, "2026-11-16", "2026-11-15")
        with self.assertRaises(ValueError):
            rp.generar(self.base, "15/11/2026", DIA)

    def test_rango_vacio(self):
        r = rp.generar(self.base, DIA, DIA)
        self.assertEqual((r.n_ordenes, r.usdt_comprado, r.balance_cop, r.inventario_usdt), (0, 0, 0, 0))
        self.assertIsNone(r.tasa_compra)
        self.assertIsNone(r.spread_pct)
        self.assertIsNone(r.ganancia_usdt)
        self.assertEqual(rp.fmt(r.ganancia_usdt), "—")
        self.assertFalse(self.base.existe())  # leer no crea la base

    def test_solo_compras_y_solo_ventas(self):
        self.base.guardar(orden(1, "BUY", "100", "3500", "0.25", INICIO))
        r = rp.generar(self.base, DIA, DIA)
        self.assertEqual((r.n_compras, r.tasa_compra, r.tasa_venta, r.ganancia_usdt), (1, D("3500"), None, None))
        self.assertEqual(r.inventario_usdt, D("99.75"))
        otra = mv.BaseMovimientos(self.dir / "otra.db")
        otra.guardar(orden(2, "SELL", "100", "3500", "0.07", INICIO, rol="TAKER"))
        r = rp.generar(otra, DIA, DIA)
        self.assertEqual((r.n_ventas, r.cop_recibido, r.ganancia_usdt), (1, D("350000"), None))
        self.assertEqual(r.inventario_usdt, D("-100.07"))
        self.assertEqual(r.comision_total, D("0.07"))   # taker fijo tal como lo trae la orden

    def test_4x1000_aparte(self):
        self.mixto()
        r = rp.generar(self.base, DIA, DIA, gmf_pct=D("0.4"))
        self.assertEqual(r.gmf_cop, D("2096"))
        self.assertEqual(r.balance_cop, D("-98000"))     # el 4x1000 no se mezcla con el balance
        self.assertIn("4x1000 estimado (COP, aparte)", [n for n, _, _ in r.filas()])
        self.assertIsNone(rp.generar(self.base, DIA, DIA).gmf_cop)


# ---------------------------------------------------------------------------
# Libro y exportación
# ---------------------------------------------------------------------------

class TestLibro(Base):
    def test_columnas_y_sin_duplicados(self):
        self.mixto()
        self.mixto()   # sincronizar dos veces no duplica
        filas = lb.filas_libro(self.base, INICIO, FIN)
        self.assertEqual(len(filas), len({f.uid for f in filas}))
        self.assertEqual(len(filas), 5)   # 3 completadas + cancelada + VES (el Libro muestra todo)
        self.assertEqual([c for c, _ in lb.COLUMNAS_LIBRO], [
            "fecha_col", "uid", "fuente", "tipo", "entrada_salida", "activo", "par", "monto_bruto", "comision",
            "monto_neto", "precio", "cop_bruto", "contraparte_apodo", "metodo_pago", "estado", "enriquecido"])
        f1 = next(f for f in filas if f.uid == "p2p:1")
        self.assertEqual((f1.cop_bruto, f1.enriquecido, f1.entrada_salida), (D("350000"), lb.ENR_NO, "Entrada"))
        self.assertIsNone(next(f for f in filas if f.uid == "p2p:6").cop_bruto)   # VES no es COP

    def test_totales_por_moneda_sin_mezclar(self):
        self.mixto()
        tot = {t.moneda: t for t in lb.totales_por_moneda(lb.filas_libro(self.base, INICIO, FIN))}
        self.assertEqual(set(tot), {"USDT", "COP"})
        self.assertEqual((tot["USDT"].entradas, tot["USDT"].salidas, tot["USDT"].comisiones),
                         (D("149.68") + D("10"), D("120.3"), D("0.62")))
        self.assertEqual((tot["COP"].entradas, tot["COP"].salidas), (D("426000"), D("524000")))

    def test_csv_xlsx_zip_legibles_e_idempotentes(self):
        self.mixto()
        self.base.guardar(orden(9, "BUY", "10", "3500", "0", INICIO + 5, apodo="=HYPERLINK(\"http://x\")"))
        self.base.guardar(orden(10, "BUY", "10", "3500", "0", INICIO + 6, apodo="@SUMA"))
        filas = lb.filas_libro(self.base, INICIO, FIN)
        rep = rp.generar(self.base, DIA, DIA)
        rutas = [self.dir / "a.csv", self.dir / "b.csv"]
        for r in rutas:
            lb.exportar_csv(r, lb.filas_libro(self.base, INICIO, FIN))
        self.assertEqual(rutas[0].read_bytes(), rutas[1].read_bytes())   # exportar dos veces = mismo archivo
        texto = rutas[0].read_text(encoding="utf-8-sig")
        lector = list(csv.reader(io.StringIO(texto), delimiter=";"))
        self.assertEqual(lector[0][0], "Fecha (hora Colombia)")
        self.assertEqual(len(lector), len(filas) + 1)
        self.assertIn(";100;0,25;99,75;3500;350000;", texto)   # coma decimal, números sin redondear
        self.assertIn("'=HYPERLINK", texto)
        self.assertIn("'@SUMA", texto)
        self.assertNotIn(";=HYPERLINK", texto)
        xlsx = lb.exportar_xlsx(self.dir / "libro.xlsx", filas)
        with zipfile.ZipFile(xlsx) as z:
            self.assertIn("xl/worksheets/sheet2.xml", z.namelist())
            hoja = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("'=HYPERLINK", hoja)
            self.assertIn("Totales por moneda", z.read("xl/workbook.xml").decode())
        paquete = lb.exportar_zip(self.dir / "sub" / "libro.zip", filas, rep, DIA, DIA)
        with zipfile.ZipFile(paquete) as z:
            self.assertEqual(sorted(z.namelist()), ["LEEME.txt", "libro.csv", "libro.xlsx", "resumen.csv"])
            leeme = z.read("LEEME.txt").decode("utf-8")
            self.assertIn(f"Rango: {DIA} a {DIA}", leeme)
            self.assertIn("DATOS PERSONALES", leeme)
            resumen = z.read("resumen.csv").decode("utf-8-sig")
            self.assertIn("Balance en COP;-168000", resumen)          # incluye las órdenes 9 y 10
            self.assertIn("Tasa promedio de compra;3494,11764706;", resumen)   # 8 decimales al exportar
            self.assertIn("USDT;", resumen)
            zipfile.ZipFile(io.BytesIO(z.read("libro.xlsx"))).testzip()
        self.assertEqual(lb.nombre_archivo("2026-11-01", "2026-11-30", ".zip"), "libro_p2p_2026-11-01_a_2026-11-30.zip")

    def test_carpeta_de_exportes_fuera_de_onedrive(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)}):
            os.environ.pop(mv.VAR_DIR_DATOS, None)
            self.assertEqual(lb.carpeta_exportes(), self.dir / "SimuladorUSDT" / "exportes")


# ---------------------------------------------------------------------------
# Enriquecimiento
# ---------------------------------------------------------------------------

DETALLE_SENSIBLE = {
    "orderNumber": "1", "counterPartNickName": "ApodoUno", "buyerRealName": "Juan Pérez Gómez",
    "email": "juan@example.com", "phone": "3001234567", "kycInfo": [{"name": "Juan Pérez Gómez",
                                                                       "idNumber": "1020304050"}],
    "payMethods": [{"payMethodName": "Nequi", "payAccount": "3001234567", "realName": "Juan Pérez Gómez"}]}


class ClienteFalso:
    """``detalle_p2p`` según un mapa número → respuesta (dict) o excepción."""

    def __init__(self, respuestas=None, defecto=None):
        self.respuestas = respuestas or {}
        self.defecto = defecto if defecto is not None else {"payMethodName": "Bancolombia S.A"}
        self.llamadas = []

    def detalle_p2p(self, numero):
        self.llamadas.append(numero)
        r = self.respuestas.get(numero, self.defecto)
        if isinstance(r, Exception):
            raise r
        return r


class TestEnriquecimiento(Base):
    def setUp(self):
        super().setUp()
        movs = []
        for i in range(1, 7):
            movs += orden(i, "BUY" if i % 2 else "SELL", "10", "3500", "0", INICIO + i * 1000)
        self.base.guardar(movs)
        self.pausas = []

    def enriquecedor(self, cliente, **kw):
        return lb.Enriquecedor(self.base, cliente, dormir=self.pausas.append, reloj=lambda: AHORA / 1000, **kw)

    def test_no_guarda_datos_personales(self):
        cliente = ClienteFalso({"6": DETALLE_SENSIBLE})
        r = self.enriquecedor(cliente, maximo=1).ejecutar()
        self.assertEqual((r.estado, r.enriquecidas), ("OK", 1))
        fila = self.base.leer_sql("SELECT * FROM libro_enriquecimiento WHERE uid = 'p2p:6'")[0]
        self.assertEqual(fila["metodo_pago"], "Nequi")
        self.assertEqual(json.loads(fila["detalle_json_reducido"]),
                         {"metodo_pago": "Nequi", "apodo": "ApodoUno", "origen": "detalle"})
        crudo = (self.dir / "movimientos.db").read_bytes() + b"".join(
            p.read_bytes() for p in self.dir.glob("movimientos.db-*"))
        for sensible in ("Juan", "juan@example.com", "3001234567", "1020304050"):
            self.assertNotIn(sensible.encode(), crudo)
        self.assertEqual(lb.reducir_detalle({"email": "a@b.co", "name": "X"}), {})

    def test_error_en_una_fila_no_aborta(self):
        cliente = ClienteFalso({"5": ErrorConsulta("HTTP 400: petición rechazada (Binance code=-1102: x)")})
        r = self.enriquecedor(cliente).ejecutar()
        self.assertEqual((r.estado, r.procesadas, r.enriquecidas, r.errores), ("OK", 6, 5, 1))
        self.assertEqual(r.pendientes, 1)    # la del error queda para reintentar (máx. 3 intentos)
        filas = {f.uid: f for f in lb.filas_libro(self.base)}
        self.assertEqual(filas["p2p:5"].enriquecido, lb.ENR_ERROR)
        self.assertEqual(filas["p2p:4"].enriquecido, lb.ENR_SI)
        self.assertTrue(all(p >= 1.2 for p in self.pausas))
        self.assertEqual(len(self.pausas), 5)

    def test_429_detiene(self):
        cliente = ClienteFalso({"4": ErrorConsulta("HTTP 429: límite de consultas excedido; espere unos minutos.")})
        r = self.enriquecedor(cliente).ejecutar()
        self.assertEqual(r.estado, "LIMITE")
        self.assertIn("429", r.mensaje)
        self.assertEqual(cliente.llamadas, ["6", "5", "4"])   # no siguió después del 429
        self.assertEqual(r.pendientes, 4)

    def test_cancelar_y_reanudar(self):
        cancelar = threading.Event()

        def progreso(texto, fraccion):
            if "2 de" in texto:
                cancelar.set()
        r = self.enriquecedor(ClienteFalso(), cancelar=cancelar, progreso=progreso).ejecutar()
        self.assertEqual(r.estado, "CANCELADO")
        self.assertIn("se conserva lo hecho", r.mensaje)
        hechas = r.enriquecidas
        self.assertGreaterEqual(hechas, 1)
        r2 = self.enriquecedor(ClienteFalso()).ejecutar()
        self.assertEqual(r2.estado, "OK")
        self.assertEqual(r2.enriquecidas + hechas, 6)
        self.assertEqual(r2.pendientes, 0)
        r3 = self.enriquecedor(ClienteFalso()).ejecutar()
        self.assertEqual(r3.procesadas, 0)   # nada que repetir: idempotente

    def test_ruta_de_detalle_no_disponible(self):
        for error in ("HTTP 404: error de Binance.", "HTTP 400: petición rechazada (Binance code=-1102: x)"):
            with self.subTest(error=error):
                self.base.escribir_meta({lb.META_DETALLE_ESTADO: None})
                cliente = ClienteFalso(defecto=ErrorConsulta(error))
                r = self.enriquecedor(cliente).ejecutar()
                self.assertEqual(r.estado, lb.DETALLE_NO_DISPONIBLE)
                self.assertIn("no está disponible", r.mensaje)
                self.assertEqual(len(cliente.llamadas), 1)        # solo se probó con UNA orden
                r2 = self.enriquecedor(cliente).ejecutar()
                self.assertEqual(r2.estado, lb.DETALLE_NO_DISPONIBLE)
                self.assertEqual(len(cliente.llamadas), 1)        # y no se reintenta

    def test_429_en_el_sondeo_no_marca_no_disponible(self):
        cliente = ClienteFalso(defecto=ErrorConsulta("HTTP 429: límite"))
        self.assertEqual(self.enriquecedor(cliente).ejecutar().estado, "LIMITE")
        self.assertEqual(self.base.leer_meta(lb.META_DETALLE_ESTADO), None)

    def test_maximo_200_por_ejecucion(self):
        self.assertEqual(lb.Enriquecedor(self.base, ClienteFalso(), maximo=500).maximo, 200)
        self.assertEqual(lb.Enriquecedor(self.base, ClienteFalso(), pausa_s=0.1).pausa_s, 1.2)
        r = self.enriquecedor(ClienteFalso(), maximo=3).ejecutar()
        self.assertEqual((r.procesadas, r.pendientes), (3, 3))


class TestHistorialP2P(Base):
    def test_sincronizar_guarda_solo_nombres_de_campos_y_metodo(self):
        from simulador import binance_privado as bp
        t = TransporteSimulado(AHORA)
        for lado in t.p2p.values():
            for d in lado:
                d["payMethodName"] = "Nequi"
                d["buyerRealName"] = "Nombre Real Secreto"
        cliente = bp.ClienteBinanceSoloLectura(cr.Credenciales(KEY, SECRET), t, url_base="http://127.0.0.1:9",
                                               reloj=lambda: AHORA / 1000)
        r = mv.Sincronizador(cliente, self.base, ahora_ms=AHORA, pausa=0, pausa_pesada=0,
                             dormir=lambda _s: None).ejecutar()
        self.assertTrue(r.ok, r.mensaje)
        claves = self.base.claves_historial_p2p()
        self.assertIn("orderNumber", claves)
        self.assertIn("payMethodName", claves)
        self.assertIn("buyerRealName", claves)   # solo el NOMBRE del campo...
        crudo = (self.dir / "movimientos.db").read_bytes() + b"".join(
            p.read_bytes() for p in self.dir.glob("movimientos.db-*"))
        self.assertNotIn(b"Nombre Real Secreto", crudo)   # ...nunca su valor
        filas = {f.uid: f for f in lb.filas_libro(self.base, solo_p2p=True)}
        self.assertTrue(filas)
        self.assertTrue(all(f.metodo_pago == "Nequi" and f.enriquecido == lb.ENR_SI for f in filas.values()))

    def test_metodo_pago_de(self):
        self.assertEqual(mv.metodo_pago_de({"payMethodName": "Nequi"}), "Nequi")
        self.assertEqual(mv.metodo_pago_de({"tradeMethods": [{"identifier": "BancolombiaSA"},
                                                             {"tradeMethodName": "Nequi"}]}), "BancolombiaSA, Nequi")
        self.assertIsNone(mv.metodo_pago_de({"orderNumber": "1"}))
        self.assertIsNone(mv.metodo_pago_de("x"))


if __name__ == "__main__":
    unittest.main()
