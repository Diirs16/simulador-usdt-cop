"""Pruebas del asistente de precios P2P (``simulador/bot_p2p.py``). Sin red: anuncios armados aquí,
transportes falsos y una base SQLite temporal.

Ejecutar con:  python -m unittest pruebas.tests_bot -v  (desde la raíz)
"""

import ast
from decimal import Decimal as D
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest import mock

from simulador import api, binance_privado as bp, bot_p2p as b, comisiones as com, movimientos as mv

RAIZ = Path(__file__).resolve().parent.parent
AHORA = 1_764_590_400_000  # 2025-12-01 12:00 UTC (cualquier instante fijo sirve)


def anuncio(precio, modo=b.VENTA, minimo="100000", maximo="5000000", disp="1000", apodo=None,
            fin="0.99", ordenes=500, reg=365, btc=None, reg_min=None, **kw):
    return b.AnuncioMercado(
        adv_no=apodo or str(precio), tipo_anunciante=b.ANUNCIANTE_POR_MODO[modo], precio=D(str(precio)),
        min_cop=D(minimo), max_cop=D(maximo), disponible_usdt=D(disp), apodo=apodo or f"R{precio}",
        finalizacion=None if fin is None else D(fin), ordenes_mes=ordenes, reg_dias=reg, btc_min=btc,
        reg_dias_min=reg_min, **kw)


def config(**kw):
    base = dict(referencia=b.REF_FIJA, precio_ref=D("3463"))
    base.update(kw)
    return b.ConfigBot(**base)


def codigos(decision):
    return {d.anuncio.apodo: d.codigo for d in decision.descartes}


# ---------------------------------------------------------------------------
# Lados, parser y formato
# ---------------------------------------------------------------------------

class TestLadosYParser(unittest.TestCase):
    def test_lados_invertidos(self):
        # VENTA compite contra vendedores (adv SELL), que se piden con tradeType=BUY; COMPRA al revés.
        self.assertEqual(b.PETICION_POR_MODO, {b.VENTA: "BUY", b.COMPRA: "SELL"})
        self.assertEqual(b.ANUNCIANTE_POR_MODO, {b.VENTA: "SELL", b.COMPRA: "BUY"})
        self.assertEqual(api.LADOS_P2P, {"compra": "BUY", "venta": "SELL"})
        tabla, _, _, _ = b.filtrar([anuncio(3500), anuncio(3496), anuncio(3498)], config())
        self.assertEqual([a.precio for a in tabla], [D("3496"), D("3498"), D("3500")])  # VENTA: más barato primero
        compra = [anuncio(p, modo=b.COMPRA) for p in (3450, 3458, 3455)]
        tabla, _, _, _ = b.filtrar(compra, config(modo=b.COMPRA))
        self.assertEqual([a.precio for a in tabla], [D("3458"), D("3455"), D("3450")])  # COMPRA: más caro primero

    def test_anuncio_del_lado_equivocado_es_formato(self):
        malo = anuncio(3497, modo=b.COMPRA, apodo="Invertido")  # adv BUY en modo VENTA
        d = b.calcular_decision([anuncio(3496), malo, anuncio(3498)], config())
        self.assertEqual(codigos(d)["Invertido"], b.FORMATO)
        self.assertIn("invertir", d.descartes[0].texto)

    def test_parser_decimal_exacto_y_campos_opcionales(self):
        datos = api.respuesta_p2p_ejemplo("BUY", precios=[3463.1, 3464.73])
        datos["data"][0]["adv"]["buyerBtcPositionLimit"] = "0.01"
        datos["data"][0]["adv"]["buyerRegDaysLimit"] = 30
        datos["data"][0]["advertiser"]["registrationTime"] = AHORA - 400 * b.DIA_MS
        a1, a2 = b.parsear_respuesta(datos, AHORA)
        self.assertEqual(a1.precio, D("3463.10"))
        self.assertIsInstance(a1.precio, D)
        self.assertEqual((a1.btc_min, a1.reg_dias_min, a1.reg_dias), (D("0.01"), 30, 400))
        self.assertEqual(a1.tipo_anunciante, "SELL")
        self.assertEqual(a1.finalizacion, D("0.99"))
        self.assertIsNone(a2.btc_min)
        self.assertIsNone(a2.reg_dias)          # registrationTime ausente → desconocido
        self.assertIsNone(a1.error_formato)

    def test_parser_tolerante_a_basura(self):
        datos = {"code": "000000", "success": True, "data": [
            "texto", {"adv": {"price": "NaN", "minSingleTransAmount": "1", "maxSingleTransAmount": "2"}},
            {"adv": {"price": "3500", "minSingleTransAmount": None, "maxSingleTransAmount": "x"}},
            {"adv": {"price": True}}]}
        anuncios = b.parsear_respuesta(datos, AHORA)
        self.assertTrue(all(a.error_formato for a in anuncios))
        d = b.calcular_decision(anuncios, config())
        self.assertEqual({x.codigo for x in d.descartes}, {b.FORMATO})
        with self.assertRaises(api.ErrorConsulta):
            b.parsear_respuesta({"code": "100001", "success": False}, AHORA)
        with self.assertRaises(api.ErrorConsulta):
            b.parsear_respuesta([], AHORA)

    def test_precios_pegados_a_mano(self):
        anuncios, errores = b.anuncios_desde_texto("3.496,03\n3496,10; 3497.5  3.498 abc", b.VENTA)
        self.assertEqual([a.precio for a in anuncios], [D("3496.03"), D("3496.10"), D("3497.5"), D("3498")])
        self.assertEqual(len(errores), 1)
        d = b.calcular_decision(anuncios, config(), ordenes_activas=0)
        self.assertEqual(len(d.tabla), 4)            # sin datos de rango/contraparte no se descartan
        self.assertEqual(d.precio_candidato, D("3496.02"))


# ---------------------------------------------------------------------------
# Filtros
# ---------------------------------------------------------------------------

class TestFiltros(unittest.TestCase):
    def mercado(self, *extra):
        return [anuncio(p) for p in (3496, 3497, 3498, 3499, 3500, 3501, 3502)] + list(extra)

    def test_rango_estrecho_trampas(self):
        d = b.calcular_decision(self.mercado(
            anuncio(3497, minimo="409000", maximo="409001", apodo="Trampa409"),
            anuncio(3497, minimo="57500", maximo="58000", apodo="Trampa57"),
            anuncio(3497, minimo="100000", maximo="140000", apodo="Corto")), config())
        c = codigos(d)
        self.assertEqual((c["Trampa409"], c["Trampa57"], c["Corto"]), (b.RANGO_ESTRECHO,) * 3)
        self.assertIn("409.000,00–409.001,00", next(x.texto for x in d.descartes if x.anuncio.apodo == "Trampa409"))

    def test_precio_anomalo_contra_mediana(self):
        mercado = [anuncio(p) for p in (3499, 3500, 3500, 3500, 3501, 3502)]
        d = b.calcular_decision(mercado + [anuncio(3479, apodo="Bajo")], config())
        self.assertEqual(d.mediana, D("3500"))
        self.assertEqual(codigos(d)["Bajo"], b.PRECIO_ANOMALO)  # 21/3500 = 0,60 % > 0,50 %
        # 3.483 (0,49 %) queda dentro del umbral por defecto.
        d = b.calcular_decision(mercado + [anuncio(3483, apodo="Casi")], config())
        self.assertNotIn("Casi", codigos(d))

    def test_fuera_de_rango(self):
        d = b.calcular_decision(self.mercado(anuncio(3497, minimo="1000000", maximo="9000000", apodo="Grande"),
                                             anuncio(3497, minimo="50000", maximo="300000", apodo="Pequeno")),
                                config(monto_objetivo_cop=D("500000")))
        self.assertEqual(codigos(d)["Grande"], b.FUERA_DE_RANGO)
        self.assertEqual(codigos(d)["Pequeno"], b.FUERA_DE_RANGO)

    def test_liquidez(self):
        d = b.calcular_decision(self.mercado(anuncio(3497, disp="99.99", apodo="Seco")), config())
        self.assertEqual(codigos(d)["Seco"], b.LIQUIDEZ)

    def test_contraparte(self):
        d = b.calcular_decision(self.mercado(
            anuncio(3497, fin="0.80", apodo="Incumple"), anuncio(3497, ordenes=5, apodo="Nuevo"),
            anuncio(3497, reg=100, apodo="Reciente"), anuncio(3497, reg=101, apodo="Veterano")), config())
        c = codigos(d)
        self.assertEqual((c["Incumple"], c["Nuevo"], c["Reciente"]), (b.CONTRAPARTE,) * 3)
        self.assertNotIn("Veterano", c)
        textos = {x.anuncio.apodo: x.texto for x in d.descartes}
        self.assertIn("80,0 %", textos["Incumple"])
        self.assertIn("5 órdenes", textos["Nuevo"])
        self.assertIn("100 días ≤ 100", textos["Reciente"])

    def test_antiguedad_desconocida_y_politica(self):
        mercado = self.mercado(anuncio(3497, reg=None, apodo="SinDato"))
        d = b.calcular_decision(mercado, config())
        self.assertNotIn("SinDato", codigos(d))
        self.assertTrue(any("no verificable" in a for a in d.avisos))
        self.assertIn("ACEPTAR_CON_AVISO", d.texto_por_que())
        estricta = config(filtros=b.FiltrosBot(desconocido_politica=b.DESCARTAR))
        d = b.calcular_decision(mercado, estricta)
        self.assertEqual(codigos(d)["SinDato"], b.CONTRAPARTE)
        self.assertIn("no verificable (política DESCARTAR)", d.descartes[0].texto)

    def test_holding_btc_presente_y_ausente(self):
        d = b.calcular_decision(self.mercado(anuncio(3497, btc=D("0.01"), apodo="ExigeBTC"),
                                             anuncio(3497, btc=None, apodo="SinCampo"),
                                             anuncio(3497, btc=D("0"), apodo="Cero")), config())
        c = codigos(d)
        self.assertEqual(c["ExigeBTC"], b.HOLDING_BTC)
        self.assertNotIn("SinCampo", c)
        self.assertNotIn("Cero", c)

    def test_antiguedad_exigida(self):
        d = b.calcular_decision(self.mercado(anuncio(3497, reg_min=90, apodo="Exige90"),
                                             anuncio(3497, reg_min=None, apodo="NoExige")), config())
        self.assertEqual(codigos(d)["Exige90"], b.ANTIGUEDAD_EXIGIDA)
        self.assertNotIn("NoExige", codigos(d))

    def test_orden_de_los_filtros(self):
        # Un anuncio que es anómalo Y de rango estrecho se reporta por el primero (PRECIO_ANOMALO).
        d = b.calcular_decision(self.mercado(anuncio(3400, minimo="409000", maximo="409001", apodo="Doble")),
                                config())
        self.assertEqual(codigos(d)["Doble"], b.PRECIO_ANOMALO)

    def test_propio_anuncio_se_excluye(self):
        d = b.calcular_decision(self.mercado(anuncio(3495, apodo="YoMismo")), config(excluir_apodo="yomismo"))
        self.assertEqual(codigos(d)["YoMismo"], b.PROPIO)


# ---------------------------------------------------------------------------
# Agresividad
# ---------------------------------------------------------------------------

class TestAgresividad(unittest.TestCase):
    ESPERADO = {b.CAUTELOSO: (2, 3, 4, 5), b.BALANCEADO: (1, 2, 3, 4), b.AGRESIVO: (1, 1, 2, 3)}

    def test_presets(self):
        for preset, esperado in self.ESPERADO.items():
            for activas, pos in zip((0, 1, 3, 5), esperado):
                with self.subTest(preset=preset, activas=activas):
                    self.assertEqual(b.posicion_objetivo(config(agresividad=preset), activas)[0], pos)
        # Más órdenes nunca adelantan la posición (ceder escalón = subir el número).
        for preset in self.ESPERADO:
            posiciones = [b.posicion_objetivo(config(agresividad=preset), n)[0] for n in range(12)]
            self.assertEqual(posiciones, sorted(posiciones))

    def test_personalizado(self):
        c = config(agresividad=b.PERSONALIZADO, niveles=((2, 2), (4, 3), (6, 6)))
        self.assertEqual([b.posicion_objetivo(c, n)[0] for n in (0, 1, 2, 3, 4, 5, 6, 9)],
                         [1, 1, 2, 2, 3, 3, 6, 6])
        self.assertIn("Nivel 3", b.posicion_objetivo(c, 7)[1])

    def test_validacion_personalizado(self):
        for niveles, texto in ((((3, 2), (2, 3), (5, 4)), "crecer"), (((1, 3), (2, 2), (5, 4)), "no pueden bajar"),
                               (((1, 0), (2, 2), (3, 3)), "1 o más"), (((0, 1), (2, 2), (3, 3)), "al menos 1"),
                               (((1, 1), (2, 2)), "exactamente 3")):
            with self.subTest(niveles=niveles):
                errores = b.validar_config(config(agresividad=b.PERSONALIZADO, niveles=niveles))
                self.assertTrue(any(texto in e for e in errores), errores)
                with self.assertRaises(ValueError):
                    b.calcular_decision([], config(agresividad=b.PERSONALIZADO, niveles=niveles))

    def test_activas_manual_tiene_prioridad(self):
        mercado = [anuncio(p) for p in (3496, 3497, 3498, 3499, 3500)]
        d = b.calcular_decision(mercado, config(ordenes_activas_manual=5), ordenes_activas=0)
        self.assertEqual(d.posicion_objetivo, 4)
        self.assertEqual(d.posicion_simulada, 4)


# ---------------------------------------------------------------------------
# Precio, piso, freno, emergencia
# ---------------------------------------------------------------------------

class TestPrecio(unittest.TestCase):
    def test_por_que_texto_esperado(self):
        """Escenario de la sección 3.8 del informe (margen 0,60 %, comisión propia 0 %)."""
        c = config(margen_min_pct=D("0.60"), comision_maker_pct=D("0"))
        rivales = [anuncio(p) for p in ("3496.00", "3496.01", "3496.03", "3497", "3498", "3499", "3500")]
        trampas = [anuncio("3470", apodo="A1"), anuncio("3530", apodo="A2"),
                   anuncio("3497", minimo="409000", maximo="409001", apodo="R1"),
                   anuncio("3497", minimo="57500", maximo="58000", apodo="R2"),
                   anuncio("3497", minimo="100000", maximo="105000", apodo="R3"),
                   anuncio("3497", disp="50", apodo="L1"), anuncio("3497", fin="0.80", apodo="C1")]
        opuestos = [anuncio(p, modo=b.COMPRA) for p in ("3457.82", "3455", "3450")]
        d = b.calcular_decision(rivales + trampas, c, precio_actual=D("3491.00"), ordenes_activas=3,
                                opuestos=opuestos)
        self.assertEqual(d.texto_por_que().splitlines(), [
            "Tier: Balanceado, 3 orden(es) activa(s) → posición objetivo #3",
            "Precio rival en #3: 3.496,03 · ventaja −0,01 → candidato 3.496,02",
            "Piso (ref 3.463,00 + margen 0,60 % + maker 0,00 % + 0,00 % (tarifa propia)): 3.483,78 · "
            "colchón protección 0,20 % → 3.490,75",
            "Resultado: 3.496,02 ≥ colchón 3.490,75 → CAMBIAR (cambio 5,02 ≥ diferencia mínima 1,00)",
            "Margen neto con 3.496,02: 0,95 % (mínimo 0,60 %)",
            "Posición simulada: #3 de 8",
            "Distancia con el lado opuesto (mejor 3.457,82): spread de ida y vuelta 38,20 COP (1,10 %)",
            "Descartados: 7 (2 PRECIO_ANOMALO, 3 RANGO_ESTRECHO, 1 LIQUIDEZ, 1 CONTRAPARTE)",
        ])
        self.assertEqual((d.accion, d.precio_final, d.posicion_simulada), (b.CAMBIAR, D("3496.02"), 3))
        self.assertEqual((d.limite, d.colchon), (D("3483.78"), D("3490.75")))

    def test_comision_maker_por_defecto_y_tarifas_inyectadas(self):
        c = config()
        cc, cv, texto = b.comisiones_efectivas(c, None, D("3463"))
        self.assertEqual((cc, cv), (D("0.0025"), D("0.0025")))       # respaldo verificado 2026-12-01
        self.assertIn("2026-12-01", texto)
        propias = com.TarifasP2P(D("0.002"), D("0.002"), D("0"), D("0"), D("0.05"), D("0.05"), fecha="2026-12-02")
        self.assertEqual(b.comisiones_efectivas(c, propias, D("3463"))[:2], (D("0.002"), D("0.002")))
        self.assertEqual(b.comisiones_efectivas(config(comision_maker_pct=D("0.1")), propias, D("3463"))[:2],
                         (D("0.001"), D("0.001")))

    def test_comision_taker_fija_se_convierte_a_porcentaje(self):
        c = config(rol=b.TAKER, monto_objetivo_cop=D("350000"))
        cc, cv, texto = b.comisiones_efectivas(c, None, D("3500"))   # 100 USDT
        self.assertEqual((cc, cv), (D("0.0007"), D("0.0007")))       # 0,07 USDT / 100 USDT
        self.assertIn("0,07 + 0,07 USDT fijos", texto)
        cc_peq, _, _ = b.comisiones_efectivas(replace_monto(c, "100000"), None, D("3500"))
        self.assertGreater(cc_peq, cc)                               # orden pequeña: pesa más

    def test_redondeo_conservador(self):
        c = config(margen_min_pct=D("0.60"), comision_maker_pct=D("0"))
        limite, colchon, _ = b.calcular_limites(c, D("3463"), D("0"), D("0"))
        self.assertEqual((limite, colchon), (D("3483.78"), D("3490.75")))   # 3483,778 ↑ · 3490,7476 ↑
        cc = config(modo=b.COMPRA, margen_min_pct=D("0.60"), comision_maker_pct=D("0"))
        techo, colchon_c, _ = b.calcular_limites(cc, D("3500"), D("0"), D("0"))
        self.assertEqual((techo, colchon_c), (D("3479.00"), D("3472.04")))  # 3479 · 3472,042 ↓
        self.assertEqual(b.techo2(D("1.001")), D("1.01"))
        self.assertEqual(b.piso2(D("1.009")), D("1.00"))

    def test_decimal_exacto(self):
        self.assertEqual(D("0.1") + D("0.2"), D("0.3"))
        self.assertNotEqual(0.1 + 0.2, 0.3)  # por qué no se usa float
        c = config(precio_ref=D("0.1"), margen_min_pct=D("200") / D("1000"), comision_maker_pct=D("0"),
                   margen_proteccion_pct=D("0"))
        self.assertEqual(b.calcular_limites(c, D("0.1") + D("0.2"), D("0"), D("0"))[0], D("0.31"))
        d = b.calcular_decision([anuncio(3496), anuncio(3497)], config())
        for v in (d.precio_final, d.limite, d.colchon, d.costo, d.margen_efectivo, d.mediana):
            self.assertIsInstance(v, D)

    def test_freno_por_colchon(self):
        # Piso con maker 0,25 %+0,25 % y margen 0,30 %: 3.490,71; colchón 0,20 % → 3.497,70.
        rivales = [anuncio(p) for p in ("3492", "3493", "3494", "3496", "3499")]
        d = b.calcular_decision(rivales, config(), ordenes_activas=0, precio_actual=D("3500"))
        self.assertTrue(d.freno)
        self.assertEqual((d.accion, d.precio_final, d.colchon), (b.FRENO, D("3497.70"), D("3497.70")))
        self.assertIn("FRENO", d.texto_por_que())
        self.assertGreaterEqual(d.margen_efectivo, D("0.003"))

    def test_emergencia_por_margen(self):
        rivales = [anuncio(p) for p in ("3480", "3481", "3482")]   # todo bajo el piso 3.490,71
        for accion, final in ((b.MANTENER_PRECIO, D("3500")), (b.SUBIR_AL_PISO, D("3490.71")), (b.PAUSAR, None)):
            with self.subTest(accion=accion):
                c = config(emergencia=b.EmergenciaBot(accion=accion))
                d = b.calcular_decision(rivales, c, ordenes_activas=0, precio_actual=D("3500"))
                self.assertTrue(d.emergencia)
                self.assertEqual((d.accion, d.accion_emergencia, d.precio_final), (b.EMERGENCIA, accion, final))
                self.assertIn("margen insuficiente", d.causa_emergencia)
        d = b.calcular_decision(rivales, config(), ordenes_activas=0)  # sin precio actual
        self.assertEqual(d.precio_final, d.colchon)

    def test_emergencia_por_minutos(self):
        rivales = [anuncio(p) for p in ("3500", "3501", "3502")]
        d = b.calcular_decision(rivales, config(), precio_actual=D("3510"), minutos_sin_ordenes=29)
        self.assertFalse(d.emergencia)
        d = b.calcular_decision(rivales, config(), precio_actual=D("3510"), minutos_sin_ordenes=30)
        self.assertTrue(d.emergencia)
        self.assertEqual((d.accion, d.precio_final), (b.EMERGENCIA, D("3510")))
        self.assertIn("30 min sin órdenes", d.causa_emergencia)
        d = b.calcular_decision(rivales, config(minutos_sin_ordenes_manual=45,
                                                emergencia=b.EmergenciaBot(accion=b.SUBIR_AL_PISO)),
                                precio_actual=D("3510"), minutos_sin_ordenes=0)
        self.assertEqual(d.precio_final, D("3490.71"))

    def test_diferencia_minima(self):
        rivales = [anuncio(p) for p in ("3500.00", "3501", "3502")]
        d = b.calcular_decision(rivales, config(), ordenes_activas=0, precio_actual=D("3499.50"))
        self.assertEqual((d.accion, d.precio_final), (b.MANTENER, D("3499.50")))   # 3.499,99 − 3.499,50 < 1
        d = b.calcular_decision(rivales, config(diferencia_min_cop=D("0.10")), ordenes_activas=0,
                                precio_actual=D("3499.50"))
        self.assertEqual((d.accion, d.precio_final), (b.CAMBIAR, D("3499.99")))

    def test_modo_compra(self):
        rivales = [anuncio(p, modo=b.COMPRA) for p in ("3458", "3457", "3455", "3450")]
        c = config(modo=b.COMPRA, precio_ref=D("3500"))
        d = b.calcular_decision(rivales, c, ordenes_activas=1)
        self.assertEqual(d.posicion_objetivo, 2)
        self.assertEqual(d.precio_candidato, D("3457.01"))   # +0,01 frente al #2
        self.assertEqual(d.limite, D("3472.00"))             # 3500 × (1 − 0,8 %)
        self.assertEqual(d.precio_final, D("3457.01"))
        self.assertEqual(d.posicion_simulada, 2)

    def test_sin_referencia_ni_rivales(self):
        d = b.calcular_decision([anuncio(3500)], b.ConfigBot())  # ULTIMA_OPERACION sin base
        self.assertIsNone(d.precio_final)
        self.assertEqual(d.accion, b.MANTENER)
        self.assertIn("Sin precio de referencia", d.texto_por_que())
        d = b.calcular_decision([], config())
        self.assertIn("Sin anuncios rivales", d.texto_por_que())
        self.assertIsNone(d.precio_final)

    def test_menos_rivales_que_la_posicion_objetivo(self):
        d = b.calcular_decision([anuncio(3500), anuncio(3501)], config(), ordenes_activas=5)
        self.assertEqual(d.posicion_objetivo, 4)
        self.assertEqual(d.precio_candidato, D("3501.01"))
        self.assertEqual(d.posicion_simulada, 3)


def replace_monto(c, monto):
    from dataclasses import replace
    return replace(c, monto_objetivo_cop=D(monto))


# ---------------------------------------------------------------------------
# Frecuencia (solo proyección)
# ---------------------------------------------------------------------------

class TestFrecuencia(unittest.TestCase):
    def test_fijo(self):
        agenda = b.proyectar_agenda(b.FrecuenciaBot(), AHORA, n=3)
        self.assertEqual([a.espera_s for a in agenda], [60, 60, 60])
        self.assertEqual(agenda[-1].en_ms, AHORA + 180_000)

    def test_humano_con_semilla_y_nunca_bajo_el_limitador(self):
        f = b.FrecuenciaBot(modo=b.HUMANO, min_s=60, max_s=120, cambio_min_cop=D("0.05"), cambio_max_cop=D("0.50"))
        a1 = b.proyectar_agenda(f, AHORA, n=20, rng=random.Random(7))
        a2 = b.proyectar_agenda(f, AHORA, n=20, rng=random.Random(7))
        self.assertEqual(a1, a2)
        self.assertTrue(all(60 <= a.espera_s <= 120 for a in a1))
        self.assertTrue(all(D("0.05") <= a.cambio_cop <= D("0.50") and isinstance(a.cambio_cop, D) for a in a1))
        self.assertGreater(len({a.espera_s for a in a1}), 1)
        # Aunque la config viniera mal, nunca proyecta más rápido que el limitador P2P.
        rapido = b.proyectar_agenda(b.FrecuenciaBot(intervalo_s=1), AHORA, n=2)
        self.assertTrue(all(a.espera_s >= api.INTERVALO_MIN_P2P_S for a in rapido))
        self.assertIn("10 s", " ".join(b.validar_config(config(frecuencia=b.FrecuenciaBot(intervalo_s=5)))))


# ---------------------------------------------------------------------------
# Persistencia de la configuración
# ---------------------------------------------------------------------------

class TestConfig(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ruta = Path(self._tmp.name) / "bot_config.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_ida_y_vuelta(self):
        c = config(agresividad=b.PERSONALIZADO, niveles=((2, 2), (4, 3), (6, 5)), comision_maker_pct=D("0.2"),
                   frecuencia=b.FrecuenciaBot(modo=b.HUMANO), filtros=b.FiltrosBot(ordenes_min=50))
        b.guardar_config(c, self.ruta)
        texto = self.ruta.read_text(encoding="utf-8")
        self.assertNotIn("secret", texto.lower())
        cargada, avisos = b.cargar_config(self.ruta)
        self.assertEqual((cargada, avisos), (c, []))

    def test_invalido_vuelve_a_defaults_con_aviso(self):
        self.ruta.write_text(json.dumps({"modo": "VENTA", "margen_min_pct": "abc", "niveles": [[1, 2]],
                                         "filtros": {"ordenes_min": "muchas"}, "frecuencia": "x"}), encoding="utf-8")
        c, avisos = b.cargar_config(self.ruta)
        self.assertEqual(c.margen_min_pct, b.ConfigBot().margen_min_pct)
        self.assertEqual(c.filtros.ordenes_min, 20)
        self.assertGreaterEqual(len(avisos), 3)
        self.ruta.write_text(json.dumps({"monto_min_cop": "900000", "monto_objetivo_cop": "100"}), encoding="utf-8")
        c, avisos = b.cargar_config(self.ruta)
        self.assertEqual(c, b.ConfigBot())
        self.assertTrue(any("fuera de rango" in a for a in avisos))
        self.ruta.write_text("{roto", encoding="utf-8")
        self.assertEqual(b.cargar_config(self.ruta), (b.ConfigBot(), [
            "No se pudo leer la configuración guardada; se usan los valores por defecto."]))
        self.assertEqual(b.cargar_config(Path(self._tmp.name) / "no.json"), (b.ConfigBot(), []))

    def test_no_guarda_config_invalida_y_ruta_fuera_de_onedrive(self):
        with self.assertRaises(ValueError):
            b.guardar_config(config(monto_objetivo_cop=D("-1")), self.ruta)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self._tmp.name}, clear=False):
            os.environ.pop(mv.VAR_DIR_DATOS, None)
            ruta = b.ruta_config()
        self.assertEqual(ruta, Path(self._tmp.name) / "SimuladorUSDT" / "datos" / "bot_config.json")
        self.assertTrue(any(l == "bot_config*.json" for l in (RAIZ / ".gitignore").read_text().splitlines()))


# ---------------------------------------------------------------------------
# Base local: referencia, órdenes activas, salud y ejecutor simulado
# ---------------------------------------------------------------------------

def p2p(numero, tipo, estado, precio, minutos_atras):
    return {"orderNumber": numero, "tradeType": tipo, "asset": "USDT", "fiat": "COP", "amount": "100",
            "totalPrice": str(D(precio) * 100), "unitPrice": precio, "orderStatus": estado,
            "createTime": AHORA - minutos_atras * 60_000, "commission": "0.25"}


class TestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = mv.BaseMovimientos(Path(self._tmp.name) / "movimientos.db", reloj=lambda: AHORA / 1000)

    def tearDown(self):
        self._tmp.cleanup()

    def test_datos_desde_la_base(self):
        movs = []
        for d in (p2p("1", "BUY", "COMPLETED", "3460", 300), p2p("2", "BUY", "COMPLETED", "3463", 200),
                  p2p("3", "BUY", "CANCELLED", "3400", 100), p2p("4", "SELL", "COMPLETED", "3500", 90),
                  p2p("5", "SELL", "TRADING", "3501", 40), p2p("6", "SELL", "BUYER_PAYED", "3502", 35)):
            movs += mv.normalizar_p2p(d)
        self.base.guardar(movs)
        self.assertEqual(b.referencia_desde_base(self.base, b.VENTA)[0], D("3463"))   # última COMPRA completada
        self.assertEqual(b.referencia_desde_base(self.base, b.COMPRA)[0], D("3500"))
        self.assertEqual(b.ordenes_activas_desde_base(self.base, b.VENTA), 2)
        self.assertEqual(b.ordenes_activas_desde_base(self.base, b.COMPRA), 0)
        self.assertEqual(b.minutos_sin_ordenes_desde_base(self.base, b.VENTA, AHORA), 35)
        self.assertEqual(self.base.leer_meta("esquema"), "2")
        vacia = mv.BaseMovimientos(Path(self._tmp.name) / "otra.db")
        self.assertEqual(b.referencia_desde_base(vacia, b.VENTA), (None, None))
        self.assertIsNone(b.minutos_sin_ordenes_desde_base(vacia, b.VENTA, AHORA))
        self.assertFalse(vacia.existe())  # leer no crea la base

    def test_semaforo_de_salud(self):
        self.assertEqual(b.leer_salud(self.base, AHORA).semaforo, b.ROJO)
        b.registrar_consulta(self.base, True, AHORA)
        self.assertEqual(b.leer_salud(self.base, AHORA + 60_000).semaforo, b.VERDE)
        b.registrar_consulta(self.base, False, AHORA + 60_000, error="HTTP 429")
        b.registrar_consulta(self.base, False, AHORA + 120_000, error="HTTP 429")
        s = b.leer_salud(self.base, AHORA + 180_000)
        self.assertEqual((s.semaforo, s.errores_consecutivos), (b.AMBAR, 2))
        for i in range(3):
            b.registrar_consulta(self.base, False, AHORA + 200_000 + i, error="sin red")
        self.assertEqual(b.leer_salud(self.base, AHORA + 240_000).semaforo, b.ROJO)
        b.registrar_consulta(self.base, True, AHORA + 300_000)
        self.assertEqual(b.leer_salud(self.base, AHORA + 300_000 + 16 * 60_000).semaforo, b.ROJO)  # dato viejo

    def test_ejecutor_simulado_registra_y_no_hay_otro(self):
        d = b.calcular_decision([anuncio(3500), anuncio(3501)], config(), ordenes_activas=0)
        texto = b.EjecutorSimulado(self.base).aplicar(d, AHORA)
        self.assertIn("no se cambió nada en Binance", texto)
        filas = self.base.leer_sql("SELECT * FROM bot_decisiones")
        self.assertEqual((len(filas), filas[0]["accion"], filas[0]["simulado"]), (1, b.CAMBIAR, 1))
        self.assertEqual(b.EjecutorAjustes.__subclasses__(), [b.EjecutorSimulado])
        with self.assertRaises(TypeError):
            class EjecutorBinance(b.EjecutorAjustes):  # noqa: F811 - debe fallar al definirse
                def aplicar(self, decision, ahora_ms):
                    return ""


# ---------------------------------------------------------------------------
# Consulta de mercado (transporte falso) y seguridad
# ---------------------------------------------------------------------------

class TestConsulta(unittest.TestCase):
    def test_dos_peticiones_y_limitador(self):
        cuerpos = []

        def transporte(cuerpo, timeout):
            cuerpos.append(cuerpo)
            return api.respuesta_p2p_ejemplo(cuerpo["tradeType"])

        reloj = [0.0]
        limitador = api.LimitadorConsultas(10, reloj=lambda: reloj[0])
        res = b.consultar_mercado(config(), transporte, limitador, AHORA, dormir=lambda s: None)
        self.assertTrue(res.ok, res.error)
        self.assertEqual([c["tradeType"] for c in cuerpos], ["BUY", "SELL"])   # VENTA: rivales y opuesto
        self.assertEqual(cuerpos[0]["payTypes"], ["Nequi"])
        self.assertEqual(cuerpos[0]["transAmount"], "500000")
        self.assertTrue(all(a.tipo_anunciante == "SELL" for a in res.competidores))
        self.assertTrue(all(a.tipo_anunciante == "BUY" for a in res.opuestos))
        reloj[0] = 5
        res2 = b.consultar_mercado(config(), transporte, limitador, AHORA, dormir=lambda s: None)
        self.assertFalse(res2.ok)
        self.assertIn("Espere", res2.error)
        self.assertEqual(len(cuerpos), 2)   # no se consultó más rápido que el limitador

    def test_fallo_de_red(self):
        def transporte(cuerpo, timeout):
            raise api.ErrorConsulta("HTTP 429: límite")
        res = b.consultar_mercado(config(), transporte, None, AHORA, dormir=lambda s: None)
        self.assertIn("429", res.error)
        self.assertEqual(b.consultar_mercado(config(), None, None).error, "Falta el transporte de red.")

    def test_ninguna_ruta_de_escritura_en_lista_blanca(self):
        prohibidas = ("update", "create", "cancel", "delete", "release", "apply", "/ads", "place",
                      "order/", "post")
        for ruta in bp.RUTAS_GET_LECTURA | bp.RUTAS_POST_LECTURA:
            for fragmento in prohibidas:
                self.assertNotIn(fragmento, ruta.lower(), ruta)
        self.assertEqual(bp.RUTAS_POST_LECTURA, frozenset({bp.RUTA_FONDOS}))
        # El módulo del bot no importa el cliente firmado, ni red, ni tkinter.
        arbol = ast.parse((RAIZ / "simulador" / "bot_p2p.py").read_text(encoding="utf-8"))
        importados = set()
        for n in ast.walk(arbol):
            if isinstance(n, ast.Import):
                importados |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                importados |= {n.module or ""} | {a.name for a in n.names}
        for prohibido in ("binance_privado", "urllib", "urllib.request", "tkinter", "socket", "http"):
            self.assertNotIn(prohibido, importados)

    def test_ast_sin_float(self):
        arbol = ast.parse((RAIZ / "simulador" / "bot_p2p.py").read_text(encoding="utf-8"))
        flotantes = [n.lineno for n in ast.walk(arbol) if isinstance(n, ast.Constant) and isinstance(n.value, float)]
        nombres = [n.lineno for n in ast.walk(arbol) if isinstance(n, ast.Name) and n.id == "float"]
        self.assertEqual((flotantes, nombres), ([], []))


if __name__ == "__main__":
    unittest.main()
