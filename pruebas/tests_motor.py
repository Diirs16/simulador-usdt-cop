"""Pruebas unitarias del motor contra el ejemplo numérico del informe (sección 5.3 y 6).

Ejecutar con:  python -I -m unittest tests.tests_motor -v  (desde la raíz)
"""

import unittest

from simulador import motor
from simulador.motor import (Operacion, Parametros, analizar_operacion, gmf_efectivo,
                   precio_maximo_compra, precio_maximo_compra_simple,
                   precio_minimo_venta, resultado_ida_y_vuelta, simular)

C = 5_000_000
PB = 3463


class TestFormulasInforme(unittest.TestCase):
    """Valores de la tabla 5.3 (C = 5.000.000 COP, Pb = 3.463)."""

    def test_caso_E_sin_costos(self):
        self.assertAlmostEqual(precio_minimo_venta(C, PB, g_in=0, g_out=0), 3463.00, places=2)

    def test_caso_D_spot_exento(self):
        self.assertAlmostEqual(precio_minimo_venta(C, PB, 0.001, 0.001, 0, 0), 3469.93, places=2)

    def test_caso_C_gmf_solo_salida(self):
        self.assertAlmostEqual(precio_minimo_venta(C, PB, 0.001, 0.001, 0, 0.004), 3483.87, places=2)

    def test_caso_A_gmf_entrada_y_salida(self):
        self.assertAlmostEqual(precio_minimo_venta(C, PB, g_in=0.004, g_out=0.004), 3490.82, places=2)

    def test_caso_B_con_red(self):
        self.assertAlmostEqual(precio_minimo_venta(C, PB, g_in=0.004, g_out=0.004, Fn=1), 3493.24, places=2)

    def test_caso_G_comision_gmf_red(self):
        v = precio_minimo_venta(C, PB, cb=0.001, cs=0.001, g_in=0.004, g_out=0.004, Fn=1)
        self.assertAlmostEqual(v, 3500.24, places=2)

    def test_caso_F_margen_objetivo(self):
        v = precio_minimo_venta(C, PB, g_in=0.004, g_out=0.004, m=0.003)
        self.assertAlmostEqual(v, 3501.29, places=2)

    def test_verificacion_a_mano_caso_A(self):
        g, q = resultado_ida_y_vuelta(C, PB, 3500, g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(q, 1438.082, places=3)
        self.assertAlmostEqual(g, 13156, delta=1)
        g, _ = resultado_ida_y_vuelta(C, PB, 3480, g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(g, -15491, delta=1)
        g, _ = resultado_ida_y_vuelta(C, PB, 3490.82, g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(g, 7, delta=2)

    def test_mercado_de_hoy(self):
        g, _ = resultado_ida_y_vuelta(C, PB, 3460, g_in=0, g_out=0)
        self.assertAlmostEqual(g, -4332, delta=1)
        g, _ = resultado_ida_y_vuelta(C, PB, 3460, g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(g, -44138, delta=1)

    def test_equilibrio_da_ganancia_cero(self):
        kw = dict(cb=0.001, cs=0.002, g_in=0.004, g_out=0.004, Fb=1500, Fs=800, Fn=1)
        ps = precio_minimo_venta(C, PB, **kw)
        g, _ = resultado_ida_y_vuelta(C, PB, ps, **kw)
        self.assertAlmostEqual(g, 0, places=4)

    def test_precio_maximo_compra(self):
        kw = dict(cb=0.001, cs=0.001, g_in=0.004, g_out=0.004)
        # Sin fijos coincide con la fórmula simplificada del informe.
        self.assertAlmostEqual(precio_maximo_compra(C, 3500, **kw),
                               precio_maximo_compra_simple(3500, **kw), places=8)
        # Es la inversa del precio mínimo de venta (también con fijos).
        kw.update(Fb=2000, Fs=1000, Fn=1)
        pb = precio_maximo_compra(C, 3500, **kw)
        self.assertAlmostEqual(precio_minimo_venta(C, pb, **kw), 3500, places=6)

    def test_factor_k(self):
        k = motor.factor_equilibrio(g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(PB * k, 3490.82, places=2)


class TestGMFExento(unittest.TestCase):
    """Tope exento: 350 UVT x 52.374 = 18.330.900 COP al mes."""

    def test_tope_en_cop(self):
        self.assertAlmostEqual(Parametros().tope_exento_cop, 18_330_900)

    def test_gmf_efectivo(self):
        # gmf_efectivo se conserva por compatibilidad (tasa sobre el monto total)...
        self.assertEqual(gmf_efectivo(5_000_000, 18_330_900), 0.0)
        self.assertAlmostEqual(gmf_efectivo(5_000_000, 0), 0.004)
        self.assertAlmostEqual(gmf_efectivo(5_000_000, 3_330_900), 0.004 * 1_669_100 / 5_000_000)
        # ...pero con cupo parcial el motor usa el cálculo exacto: si salen C = 5.000.000 con
        # 3.330.900 de cupo, el GMF es 0,004·(X − 3.330.900) con X = C − GMF: 6.649,8 COP, no los
        # 6.667,5 del modelo anterior (que usaba C como base gravable). Con cupo 0 coinciden.
        X, gmf = motor.monto_desde_debito(5_000_000, 3_330_900)
        self.assertAlmostEqual(gmf, 0.004 * 1_669_100 / 1.004, places=6)
        self.assertAlmostEqual(gmf, 6649.80, places=2)
        self.assertAlmostEqual(5_000_000 - 5_000_000 / (1 + gmf_efectivo(5_000_000, 3_330_900)), 6667.50,
                               places=1)
        self.assertAlmostEqual(motor.monto_desde_debito(5_000_000, 0)[1],
                               5_000_000 - 5_000_000 / (1 + gmf_efectivo(5_000_000, 0)), places=8)

    def test_simulacion_agota_cupo_en_cuarta_compra(self):
        """Con compras de 5.000.000 el cupo se agota en ~3,7 compras (sección 4.2).

        Valores exactos: el cupo consume lo transferido X (no el GMF) y el GMF de la 4.ª compra
        es 0,004·(X − 3.330.900) = 6.649,8 COP (antes 6.667,5 con C como base).
        """
        p = Parametros(slippage_compra_cop=0, slippage_venta_cop=0,
                       gmf_entrada_activo=True, gmf_salida_activo=False)
        ops = [Operacion(3463, 3500, 5_000_000)] * 5
        rs, resumen = simular(ops, p)
        self.assertEqual([r.g_in for r in rs[:3]], [0.0, 0.0, 0.0])
        X4 = (5_000_000 + 0.004 * 3_330_900) / 1.004
        self.assertAlmostEqual(rs[3].pago_compra, X4, places=6)
        self.assertAlmostEqual(rs[3].gmf_entrada, 5_000_000 - X4, places=6)
        self.assertAlmostEqual(rs[3].gmf_entrada, 6649.80, places=2)
        self.assertAlmostEqual(rs[3].g_in, (5_000_000 - X4) / X4)
        self.assertAlmostEqual(rs[3].gmf_entrada, 5_000_000 - 5_000_000 / (1 + rs[3].g_in))
        self.assertAlmostEqual(rs[4].g_in, 0.004)
        self.assertEqual(resumen.cupo_agotado_en, 4)
        # Cupo consumido = X de cada compra: 3 × 5.000.000 + X4 + 5.000.000/1,004.
        self.assertAlmostEqual(rs[3].cupo_consumido, X4, places=6)
        self.assertAlmostEqual(rs[4].acumulado_despues, 15_000_000 + X4 + 5_000_000 / 1.004, places=4)
        # La 5.ª operación coincide con la fórmula pura con g_in = 0,004.
        g, _ = resultado_ida_y_vuelta(5_000_000, 3463, 3500, g_in=0.004, g_out=0)
        self.assertAlmostEqual(rs[4].neto_cop, g, places=6)

    def test_salida_tambien_consume_cupo(self):
        p = Parametros(slippage_compra_cop=0, slippage_venta_cop=0, gmf_salida_activo=True)
        rs, _ = simular([Operacion(3463, 3500, 10_000_000)] * 2, p)
        # Op. 1: entrada exenta (10M, consume 10M de cupo); el retiro R (~10,1M) excede el restante
        # (8.330.900): GMF exacto = 0,004·(R − 8.330.900), el retiro consume R de cupo.
        r0 = rs[0]
        self.assertEqual(r0.g_in, 0.0)
        self.assertAlmostEqual(r0.gmf_salida, 0.004 * (r0.ingreso_venta - 8_330_900), places=6)
        self.assertAlmostEqual(r0.neto_final, r0.ingreso_venta - r0.gmf_salida, places=6)
        self.assertAlmostEqual(r0.acumulado_despues, 10_000_000 + r0.ingreso_venta, places=6)
        self.assertAlmostEqual(r0.dinero_sale, 10_000_000 + r0.ingreso_venta + r0.gmf_salida, places=6)
        self.assertGreater(r0.g_out, 0.0)
        self.assertLess(r0.g_out, 0.004)
        self.assertAlmostEqual(rs[1].g_in, 0.004)
        self.assertAlmostEqual(rs[1].g_out, 0.004)

    def test_acumulado_inicial(self):
        p = Parametros(gmf_acumulado_mes_cop=18_330_900)
        r = analizar_operacion(Operacion(3463, 3500, 1_000_000), p, p.gmf_acumulado_mes_cop)
        self.assertAlmostEqual(r.g_in, 0.004)


class TestOperacion(unittest.TestCase):

    def test_caso_A_via_operacion(self):
        """El motor de alto nivel reproduce el caso A con slippage y red en cero."""
        p = Parametros(fijo_red_usdt=0, slippage_compra_cop=0, slippage_venta_cop=0,
                       gmf_salida_activo=True, gmf_exento_uvt=0)
        r = analizar_operacion(Operacion(PB, 3500, C), p)
        self.assertAlmostEqual(r.neto_cop, 13156, delta=1)
        self.assertAlmostEqual(r.ps_min, 3490.82, places=2)
        self.assertEqual(r.veredicto, "GANA")

    def test_caso_G_via_operacion(self):
        # El caso G incluye 1 USDT de red: se activa explícitamente (por defecto la red es interna).
        p = Parametros(comision_compra_pct=0.1, comision_venta_pct=0.1, usa_red_usdt=True, fijo_red_usdt=1,
                       slippage_compra_cop=0, slippage_venta_cop=0,
                       gmf_salida_activo=True, gmf_exento_uvt=0)
        r = analizar_operacion(Operacion(PB, 3480, C), p)
        self.assertAlmostEqual(r.ps_min, 3500.24, places=2)
        self.assertEqual(r.veredicto, "PIERDE")

    def test_desglose_cuadra(self):
        """Movimiento de precio - costos = neto, para cualquier combinación."""
        p = Parametros(comision_compra_pct=0.1, comision_venta_pct=0.2, fijo_compra_cop=1500,
                       fijo_venta_cop=900, gmf_salida_activo=True, gmf_acumulado_mes_cop=15_000_000)
        r = analizar_operacion(Operacion(3470, 3530, 1000, "USDT"), p, p.gmf_acumulado_mes_cop)
        self.assertAlmostEqual(r.movimiento_precio - r.costo_total, r.neto_cop, places=6)
        self.assertAlmostEqual(r.capital, 3_470_000)
        # Cupo parcial (quedan 3.330.900): el GMF exacto de la compra es 0,004·(X − restante) y el
        # cupo consume X; el retiro grava todo R porque el cupo ya se agotó con la compra.
        X, gmf = motor.monto_desde_debito(3_470_000, 3_330_900)
        self.assertAlmostEqual(r.gmf_entrada, gmf, places=6)
        self.assertAlmostEqual(r.pago_compra, X, places=6)
        self.assertAlmostEqual(r.gmf_salida, 0.004 * r.ingreso_venta, places=6)
        self.assertAlmostEqual(r.cupo_consumido, X + r.ingreso_venta, places=6)
        # Con red activa también cuadra.
        p.usa_red_usdt = True
        r = analizar_operacion(Operacion(3470, 3530, 1000, "USDT"), p, p.gmf_acumulado_mes_cop)
        self.assertGreater(r.red, 0)
        self.assertAlmostEqual(r.movimiento_precio - r.costo_total, r.neto_cop, places=6)

    def test_slippage_en_equilibrio(self):
        """El equilibrio cotizado incluye el slippage de ambos lados."""
        p = Parametros(fijo_red_usdt=0, slippage_compra_cop=3, slippage_venta_cop=3,
                       gmf_entrada_activo=False)
        r = analizar_operacion(Operacion(3463, 3470, C), p)
        self.assertAlmostEqual(r.ps_min, 3469.0, places=6)
        self.assertAlmostEqual(r.pb_max, 3464.0, places=6)

    def test_veredictos_ejemplo(self):
        rs, resumen = simular(motor.operaciones_ejemplo(), Parametros())
        self.assertEqual(len(rs), 10)
        self.assertGreater(resumen.n_gana, 0)
        self.assertGreater(resumen.n_pierde, 0)
        self.assertGreaterEqual(resumen.n_equilibrio, 1)
        for r in rs:
            self.assertEqual(r.veredicto == "GANA", r.margen_equilibrio > Parametros().tolerancia_equilibrio_cop)
        self.assertIn("superan el punto de equilibrio", motor.generar_conclusiones(rs, resumen, Parametros()))

    def test_errores(self):
        with self.assertRaises(ValueError):
            analizar_operacion(Operacion(3463, 3500, 0), Parametros())
        with self.assertRaises(ValueError):
            analizar_operacion(Operacion(3463, 3500, 2, "USDT"), Parametros(usa_red_usdt=True, fijo_red_usdt=5))
        self.assertTrue(Parametros(comision_compra_pct=-1).validar())
        self.assertFalse(Parametros().validar())

    def test_formato(self):
        self.assertEqual(motor.fmt_num(1234567.891, 2), "1.234.567,89")
        self.assertEqual(motor.fmt_cop(-15491), "-$ 15.491")
        self.assertEqual(motor.fmt_pct(0.00803, 3), "0,803 %")


class TestPerfilDavivienda(unittest.TestCase):
    """Perfil Davivienda + Daviplata (investigacion/investigacion_davivienda_daviplata.md)."""

    def test_cupo_exento_por_cuenta(self):
        self.assertAlmostEqual(motor.cupo_exento_cuenta(motor.CUENTA_DAVIPLATA), 3_404_310)
        self.assertAlmostEqual(motor.cupo_exento_cuenta(motor.CUENTA_DAVIVIENDA_MARCADA), 18_330_900)
        self.assertEqual(motor.cupo_exento_cuenta(motor.CUENTA_DAVIVIENDA_NO_MARCADA), 0)
        for cuenta, uvt in motor.CUENTAS_GMF.items():
            p = Parametros(**motor.perfil_davivienda(cuenta))
            self.assertEqual(p.gmf_exento_uvt, uvt)
            self.assertAlmostEqual(p.tope_exento_cop, motor.cupo_exento_cuenta(cuenta))

    def test_gmf_solo_sobre_el_debito_y_exceso_del_cupo(self):
        p = Parametros(**motor.perfil_davivienda(motor.CUENTA_DAVIPLATA))
        self.assertFalse(p.gmf_salida_activo)  # el crédito de la venta no causa 4x1000
        rs, _ = simular([Operacion(3463, 3500, 3_000_000), Operacion(3463, 3500, 1_000_000)], p)
        self.assertEqual(rs[0].g_in, 0.0)
        # Exacto: quedan 404.310 de cupo; GMF = 0,004·(X − 404.310) con X = 1.000.000 − GMF.
        X, gmf = motor.monto_desde_debito(1_000_000, 404_310)
        self.assertAlmostEqual(rs[1].gmf_entrada, gmf, places=6)
        self.assertAlmostEqual(gmf, 0.004 * (1_000_000 - 404_310) / 1.004, places=6)
        self.assertAlmostEqual(rs[1].g_in, gmf / X)
        self.assertEqual(rs[1].gmf_salida, 0.0)
        self.assertAlmostEqual(rs[1].dinero_entra, rs[1].ingreso_venta)  # el crédito no paga
        p0 = Parametros(**motor.perfil_davivienda(motor.CUENTA_DAVIVIENDA_NO_MARCADA))
        self.assertAlmostEqual(analizar_operacion(Operacion(3463, 3500, 1_000_000), p0).g_in, 0.004)

    def test_advertencia_tope_210_5_uvt(self):
        p = Parametros(**motor.perfil_davivienda())
        self.assertAlmostEqual(p.tope_movimientos_cop, 11_024_727)
        # 2 operaciones de 3 M: compras + ventas ~ 12 M > 11.024.727 en la 2.ª.
        rs, res = simular([Operacion(3463, 3470, 3_000_000)] * 2, p)
        self.assertFalse(rs[0].supera_tope_movimientos)
        self.assertTrue(rs[1].supera_tope_movimientos)
        self.assertEqual(res.tope_movimientos_superado_en, 2)
        self.assertIn("210,5 UVT", motor.aviso_tope_movimientos(res))
        self.assertIn("Tope mensual de movimientos", motor.generar_conclusiones(rs, res, p))
        # Por debajo del tope no hay aviso; con tope 0 (por defecto) tampoco.
        _, res = simular([Operacion(3463, 3470, 1_000_000)], p)
        self.assertEqual(motor.aviso_tope_movimientos(res), "")
        _, res = simular([Operacion(3463, 3470, 20_000_000)], Parametros())
        self.assertEqual(motor.aviso_tope_movimientos(res), "")
        # Acumulado inicial ya por encima: superado desde el inicio.
        _, res = simular([Operacion(3463, 3470, 100_000)],
                         Parametros(**motor.perfil_davivienda(), movimientos_acumulado_mes_cop=12e6))
        self.assertEqual(res.tope_movimientos_superado_en, 0)

    def test_retiros_gratis_y_cobro(self):
        p = Parametros(**{**motor.perfil_davivienda(), "costo_retiro_extra_cop": 2380})
        rs, _ = simular([Operacion(3463, 3500, 500_000)] * 6, p)
        self.assertEqual([r.costo_retiro for r in rs], [0, 0, 0, 0, 2380, 2380])
        self.assertEqual(rs[4].fijos, 2380)
        self.assertAlmostEqual(rs[4].movimiento_precio - rs[4].costo_total, rs[4].neto_cop, places=6)

    def test_estados_con_advertencia_del_perfil(self):
        est = motor.estados_perfil_davivienda(motor.CUENTA_DAVIPLATA)
        self.assertEqual(est["gmf_exento_uvt"]["estado"], "VERIFICADO")
        self.assertIn(est["costo_retiro_extra_cop"]["estado"], motor.ESTADOS_CON_ADVERTENCIA)
        self.assertIn(est["gmf_salida_activo"]["estado"], motor.ESTADOS_CON_ADVERTENCIA)
        marcada = motor.estados_perfil_davivienda(motor.CUENTA_DAVIVIENDA_MARCADA)
        self.assertIn(marcada["gmf_exento_uvt"]["estado"], motor.ESTADOS_CON_ADVERTENCIA)
        self.assertIn(marcada["fijo_compra_cop"]["estado"], motor.ESTADOS_CON_ADVERTENCIA)
        avisos = motor.parametros_con_advertencia(estados=est)
        self.assertTrue(any("CONTRADICTORIO" in a and "retiro" in a for a in avisos))
        self.assertTrue(set(est) <= set(motor.PARAM_INFO))


class TestMaker(unittest.TestCase):
    """Ciclo maker: vender USDT por COP y recomprar más barato; plataforma 0,4 % + 4x1000.

    Las fórmulas se prueban con 0,4 % explícito; el valor por defecto pasó a 0,5 % (2 × maker 0,25 %,
    verificado el 2026-12-01) y se comprueba aparte en ``test_comision_por_defecto``."""

    def test_formula(self):
        r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4)
        self.assertAlmostEqual(r.cop_recibidos, 700_000)
        self.assertAlmostEqual(r.gmf_cop, 700_000 - 700_000 / 1.004)
        self.assertAlmostEqual(r.usdt_recomprados, 700_000 / 1.004 / 3200)
        self.assertAlmostEqual(r.comision, r.usdt_recomprados * 0.004)
        self.assertAlmostEqual(r.capital_final, r.usdt_recomprados * 0.996)
        self.assertAlmostEqual(r.ganancia_neta, r.capital_final - 200)
        self.assertEqual(r.veredicto, "GANA")

    def test_sin_gmf_es_la_formula_de_la_tabla(self):
        r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.0)
        self.assertAlmostEqual(r.capital_final, 700_000 / 3200 * 0.996)
        self.assertEqual(r.gmf_cop, 0.0)

    def test_equilibrio_y_perdida(self):
        tc = 3500 * 0.996 / 1.004
        eq = motor.calcular_maker(1000, 3500, tc, 0.4)
        self.assertAlmostEqual(eq.ganancia_neta, 0.0, places=9)
        self.assertEqual(eq.veredicto, "EQUILIBRIO")
        self.assertAlmostEqual(eq.tasa_compra_max, tc)
        malo = motor.calcular_maker(1000, 3500, 3600, 0.4)
        self.assertAlmostEqual(malo.tasa_venta_min, 3600 * 1.004 / 0.996)
        self.assertEqual(malo.veredicto, "PIERDE")

    def test_comision_por_defecto(self):
        """Maker 0,25 % por lado (binance.com/es/fee/p2pFeeRate, 2026-12-01) × 2 órdenes = 0,5 %."""
        self.assertEqual(motor.COMISION_MAKER_CICLO_PCT, 0.5)
        r = motor.calcular_maker(200, 3500, 3200)
        self.assertEqual(r.comision_pct, 0.5)
        self.assertAlmostEqual(r.comision, r.usdt_recomprados * 0.005)

    def test_validacion(self):
        for args in ((0, 1, 1), (1, 0, 1), (1, 1, 0), (1, 1, 1, 100), (1, 1, 1, -1), (1, 1, 1, 0.4, 100)):
            with self.assertRaises(ValueError):
                motor.calcular_maker(*args)


class TestHelpersGMF(unittest.TestCase):
    """4x1000 exacto: solo débitos, base = monto transferido X, el cupo consume X."""

    def test_debito_con_gmf(self):
        self.assertEqual(motor.debito_con_gmf(1_000_000, 0), (1_004_000, 4_000))
        self.assertEqual(motor.debito_con_gmf(1_000_000, 2_000_000), (1_000_000, 0.0))
        C, gmf = motor.debito_con_gmf(1_000_000, 400_000)
        self.assertAlmostEqual(gmf, 2_400)
        self.assertAlmostEqual(C, 1_002_400)
        self.assertEqual(motor.debito_con_gmf(1_000_000, -5)[1], 4_000)  # restante negativo = 0

    def test_ida_y_vuelta(self):
        for X in (1.0, 250_000.0, 3_404_310.0, 5_000_000.0, 18_330_900.0, 40_000_000.0):
            for restante in (0.0, 1_000.0, 3_330_900.0, X, X + 1, 50_000_000.0):
                C, gmf = motor.debito_con_gmf(X, restante)
                X2, gmf2 = motor.monto_desde_debito(C, restante)
                self.assertAlmostEqual(X2, X, places=6)
                self.assertAlmostEqual(gmf2, gmf, places=6)

    def test_monto_desde_debito_casos(self):
        self.assertEqual(motor.monto_desde_debito(1_000_000, 1_000_000), (1_000_000, 0.0))
        X, gmf = motor.monto_desde_debito(1_004_000, 0)
        self.assertAlmostEqual(X, 1_000_000)
        self.assertAlmostEqual(gmf, 4_000)

    def test_consumo_de_cupo_es_X(self):
        p = Parametros(slippage_compra_cop=0, slippage_venta_cop=0, gmf_exento_uvt=0)
        r = analizar_operacion(Operacion(3463, 3500, 1_004_000), p)
        self.assertAlmostEqual(r.pago_compra, 1_000_000)
        self.assertAlmostEqual(r.gmf_entrada, 4_000)
        self.assertAlmostEqual(r.cupo_consumido, 1_000_000)
        self.assertAlmostEqual(r.dinero_sale, 1_004_000)
        self.assertAlmostEqual(r.dinero_entra, r.ingreso_venta)

    def test_casos_informe_sin_cupo_no_cambian(self):
        """Con restante = 0 el cálculo exacto da lo mismo que las fórmulas del informe."""
        p = Parametros(slippage_compra_cop=0, slippage_venta_cop=0, gmf_salida_activo=True,
                       gmf_exento_uvt=0)
        r = analizar_operacion(Operacion(PB, 3500, C), p)
        g, q = resultado_ida_y_vuelta(C, PB, 3500, g_in=0.004, g_out=0.004)
        self.assertAlmostEqual(r.neto_cop, g, places=6)
        self.assertAlmostEqual(r.usdt_netos, q, places=9)


class TestCupoAgotado(unittest.TestCase):
    """Aviso de cupo exento agotado y subida mínima con el 4x1000 completo."""

    def test_aviso_en_la_operacion_n(self):
        p = Parametros(slippage_compra_cop=0, slippage_venta_cop=0)
        rs, res = simular([Operacion(3463, 3500, 5_000_000)] * 5, p)
        aviso = motor.aviso_cupo_gmf(res, p)
        self.assertIn("operación #4", aviso)
        self.assertIn("350 UVT = $ 18.330.900", aviso)
        self.assertIn("0,40 %", aviso)
        # Las conclusiones usan la misma cifra.
        self.assertIn(aviso.lstrip("⚠ "), motor.generar_conclusiones(rs, res, p))

    def test_aviso_al_iniciar(self):
        p = Parametros(gmf_acumulado_mes_cop=18_330_900)
        _, res = simular([Operacion(3463, 3500, 1_000_000)], p)
        self.assertEqual(res.cupo_agotado_en, 0)
        self.assertIn("ya estaba agotado al iniciar", motor.aviso_cupo_gmf(res, p))
        p0 = Parametros(gmf_exento_uvt=0)
        _, res = simular([Operacion(3463, 3500, 1_000_000)], p0)
        self.assertIn("no tiene cupo", motor.aviso_cupo_gmf(res, p0))

    def test_sin_aviso(self):
        p = Parametros()
        rs, res = simular([Operacion(3463, 3500, 1_000_000)], p)
        self.assertEqual(motor.aviso_cupo_gmf(res, p), "")
        self.assertIn("no se agotó", motor.generar_conclusiones(rs, res, p))
        # Sin débitos gravados nunca hay aviso, aunque el cupo sea 0.
        p = Parametros(gmf_entrada_activo=False, gmf_exento_uvt=0)
        _, res = simular([Operacion(3463, 3500, 1_000_000)], p)
        self.assertEqual(motor.aviso_cupo_gmf(res, p), "")

    def test_margen_minimo_sin_costos_extra(self):
        base = dict(slippage_compra_cop=0, slippage_venta_cop=0)
        _, spread, pct = motor.margen_minimo_sin_cupo(Parametros(**base), 3463)
        self.assertAlmostEqual(pct, 0.004, places=9)          # solo la compra gravada
        self.assertAlmostEqual(spread, 3463 * 0.004, places=6)
        _, _, pct2 = motor.margen_minimo_sin_cupo(Parametros(**base, gmf_salida_activo=True), 3463)
        self.assertAlmostEqual(pct2, 1.004 / 0.996 - 1, places=9)  # ≈ 0,80 % con ambos débitos
        self.assertAlmostEqual(pct2, motor.margen_minimo_sin_cupo_simple(
            Parametros(gmf_salida_activo=True)), places=12)

    def test_margen_minimo_coincide_con_ps_min_si_ya_estaba_agotado(self):
        p = Parametros(comision_compra_pct=0.1, fijo_compra_cop=1500, gmf_salida_activo=True,
                       usa_red_usdt=True, gmf_acumulado_mes_cop=20_000_000)
        rs, res = simular([Operacion(3463, 3500, 4_000_000), Operacion(3480, 3470, 2_000_000)], p)
        for r in rs:
            self.assertAlmostEqual(r.ps_min_sin_cupo, r.ps_min, places=6)
            self.assertAlmostEqual(r.spread_min_sin_cupo, r.spread_minimo, places=6)
        self.assertAlmostEqual(res.spread_min_sin_cupo_max, res.spread_min_max, places=6)
        ps, spread, _ = motor.margen_minimo_sin_cupo(p, 3463, 4_000_000)
        self.assertAlmostEqual(ps, rs[0].ps_min, places=6)

    def test_margen_minimo_mayor_con_cupo_libre(self):
        r = analizar_operacion(Operacion(3463, 3500, 1_000_000), Parametros())
        self.assertEqual(r.g_in, 0.0)
        self.assertGreater(r.ps_min_sin_cupo, r.ps_min)


class TestRedUSDT(unittest.TestCase):
    """Red interna (0) frente a mover USDT por la blockchain (fijo_red_usdt)."""

    def test_apagado_no_cobra_aunque_haya_fijo(self):
        p = Parametros(fijo_red_usdt=1, usa_red_usdt=False)
        self.assertEqual(p.red_usdt_efectiva, 0.0)
        r = analizar_operacion(Operacion(3463, 3500, 1_000_000), p)
        self.assertEqual(r.red, 0.0)
        self.assertAlmostEqual(r.usdt_netos, r.usdt_brutos)
        self.assertIn("Operación interna", motor.generar_conclusiones([r], simular([r.operacion], p)[1], p))

    def test_encendido_es_el_comportamiento_previo(self):
        p = Parametros(fijo_red_usdt=1, usa_red_usdt=True)
        self.assertEqual(p.red_usdt_efectiva, 1.0)
        r = analizar_operacion(Operacion(3463, 3500, 1_000_000), p)
        self.assertAlmostEqual(r.usdt_brutos - r.usdt_netos, 1.0)
        self.assertAlmostEqual(r.red, 3500)
        kw = dict(g_in=0.004, g_out=0.0, Fn=1)
        p = Parametros(usa_red_usdt=True, slippage_compra_cop=0, slippage_venta_cop=0, gmf_exento_uvt=0)
        r = analizar_operacion(Operacion(PB, 3500, C), p)
        self.assertAlmostEqual(r.neto_cop, resultado_ida_y_vuelta(C, PB, 3500, **kw)[0], places=6)

    def test_info_y_perfil(self):
        self.assertIn("usa_red_usdt", motor.PARAM_INFO)
        self.assertEqual(motor.PARAM_INFO["usa_red_usdt"]["estado"], "SUPUESTO DE LA APP")
        self.assertFalse(Parametros(**motor.perfil_davivienda()).usa_red_usdt)

    def test_claves_de_costos(self):
        r = analizar_operacion(Operacion(3463, 3500, 1_000_000), Parametros())
        claves = set(r.costos())
        self.assertIn("4x1000 al pagar la compra", claves)
        self.assertIn("4x1000 al retirar lo vendido", claves)
        self.assertNotIn("4x1000 entrada", claves)
        conceptos = [k for k, _ in motor.lineas_desglose(r)]
        self.assertIn("Dinero que sale de la cuenta (paga 4x1000)", conceptos)
        self.assertIn("Dinero que entra (no paga 4x1000)", conceptos)


class TestMakerCupoYRed(unittest.TestCase):
    """Maker con cupo exento parcial y costo de red."""

    def test_sin_cupo_ni_red_reproduce_formulas(self):
        r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4, 0.0, 0.0)
        self.assertAlmostEqual(r.tasa_compra_max, 3500 * 0.996 / 1.004)
        self.assertAlmostEqual(r.tasa_venta_min, 3200 * 1.004 / 0.996)
        self.assertAlmostEqual(r.cop_pagados + r.gmf_cop, r.cop_recibidos)
        self.assertAlmostEqual(r.margen_minimo_pct, 1 - 0.996 / 1.004)
        self.assertAlmostEqual(r.margen_minimo_sin_cupo_pct, r.margen_minimo_pct)

    def test_cupo_parcial(self):
        cupo = 300_000.0
        r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4, cupo)
        X, gmf = motor.monto_desde_debito(700_000, cupo, 0.004)
        self.assertAlmostEqual(r.cop_pagados, X)
        self.assertAlmostEqual(r.gmf_cop, gmf)
        self.assertAlmostEqual(r.gmf_cop, 0.004 * (X - cupo))
        self.assertAlmostEqual(r.cupo_consumido, cupo)
        self.assertLess(r.gmf_cop, 700_000 - 700_000 / 1.004)
        self.assertLess(r.margen_minimo_pct, r.margen_minimo_sin_cupo_pct)
        # Los equilibrios exactos dan ganancia ≈ 0.
        eq = motor.calcular_maker(200, 3500, r.tasa_compra_max, 0.4, 0.4, cupo)
        self.assertAlmostEqual(eq.ganancia_neta, 0.0, places=9)
        eq = motor.calcular_maker(200, r.tasa_venta_min, 3200, 0.4, 0.4, cupo)
        self.assertAlmostEqual(eq.ganancia_neta, 0.0, places=9)
        # Venta mínima dentro del cupo (todo exento).
        r = motor.calcular_maker(10, 3500, 3200, 0.4, 0.4, 1_000_000)
        self.assertEqual(r.gmf_cop, 0.0)
        eq = motor.calcular_maker(10, r.tasa_venta_min, 3200, 0.4, 0.4, 1_000_000)
        self.assertAlmostEqual(eq.ganancia_neta, 0.0, places=9)
        self.assertAlmostEqual(r.tasa_venta_min, 3200 / 0.996)

    def test_con_red(self):
        r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4, 0.0, 1.0)
        base = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4)
        self.assertAlmostEqual(r.capital_final, base.capital_final - 1.0)
        self.assertAlmostEqual(r.tasa_compra_max, 700_000 / 1.004 * 0.996 / 201)
        for cupo in (0.0, 250_000.0):
            r = motor.calcular_maker(200, 3500, 3200, 0.4, 0.4, cupo, 1.0)
            self.assertAlmostEqual(motor.calcular_maker(200, 3500, r.tasa_compra_max, 0.4, 0.4, cupo,
                                                        1.0).ganancia_neta, 0.0, places=9)
            self.assertAlmostEqual(motor.calcular_maker(200, r.tasa_venta_min, 3200, 0.4, 0.4, cupo,
                                                        1.0).ganancia_neta, 0.0, places=9)
        with self.assertRaises(ValueError):
            motor.calcular_maker(200, 3500, 3200, 0.4, 0.4, 0.0, -1)

    def test_montos_mostrados_cuadran(self):
        for capital, tv, cupo in ((200, 3500, 0.0), (137.37, 3517.33, 123_456.7), (999.99, 3481.1, 0.0),
                                  (55.5, 3499.99, 1e9), (1234.56, 3466.66, 2_000_000.0)):
            r = motor.calcular_maker(capital, tv, 3400, 0.4, 0.4, cupo)
            recibidos, pagados, gmf = r.montos_mostrados()
            self.assertEqual(recibidos, pagados + gmf)
            self.assertLessEqual(abs(gmf - r.gmf_cop), 1.0)


if __name__ == "__main__":
    unittest.main()
