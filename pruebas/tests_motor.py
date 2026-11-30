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
        self.assertEqual(gmf_efectivo(5_000_000, 18_330_900), 0.0)
        self.assertAlmostEqual(gmf_efectivo(5_000_000, 0), 0.004)
        self.assertAlmostEqual(gmf_efectivo(5_000_000, 3_330_900), 0.004 * 1_669_100 / 5_000_000)

    def test_simulacion_agota_cupo_en_cuarta_compra(self):
        """Con compras de 5.000.000 el cupo se agota en ~3,7 compras (sección 4.2)."""
        p = Parametros(fijo_red_usdt=0, slippage_compra_cop=0, slippage_venta_cop=0,
                       gmf_entrada_activo=True, gmf_salida_activo=False)
        ops = [Operacion(3463, 3500, 5_000_000)] * 5
        rs, resumen = simular(ops, p)
        self.assertEqual([r.g_in for r in rs[:3]], [0.0, 0.0, 0.0])
        self.assertAlmostEqual(rs[3].g_in, 0.004 * (5_000_000 - 3_330_900) / 5_000_000)
        self.assertAlmostEqual(rs[3].gmf_entrada, 5_000_000 - 5_000_000 / (1 + rs[3].g_in))
        self.assertAlmostEqual(rs[4].g_in, 0.004)
        self.assertEqual(resumen.cupo_agotado_en, 4)
        self.assertAlmostEqual(rs[4].acumulado_despues, 25_000_000)
        # La 5.ª operación coincide con la fórmula pura con g_in = 0,004.
        g, _ = resultado_ida_y_vuelta(5_000_000, 3463, 3500, g_in=0.004, g_out=0)
        self.assertAlmostEqual(rs[4].neto_cop, g, places=6)

    def test_salida_tambien_consume_cupo(self):
        p = Parametros(fijo_red_usdt=0, slippage_compra_cop=0, slippage_venta_cop=0,
                       gmf_salida_activo=True)
        rs, _ = simular([Operacion(3463, 3500, 10_000_000)] * 2, p)
        # Op. 1: entrada exenta (10M); la salida (~10,1M) excede el restante (8,33M).
        self.assertEqual(rs[0].g_in, 0.0)
        self.assertGreater(rs[0].g_out, 0.0)
        self.assertLess(rs[0].g_out, 0.004)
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
        p = Parametros(comision_compra_pct=0.1, comision_venta_pct=0.1, fijo_red_usdt=1,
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
            analizar_operacion(Operacion(3463, 3500, 2, "USDT"), Parametros(fijo_red_usdt=5))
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
        self.assertAlmostEqual(rs[1].g_in, 0.004 * (1_000_000 - 404_310) / 1_000_000)
        self.assertEqual(rs[1].gmf_salida, 0.0)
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
    """Ciclo maker: vender USDT por COP y recomprar más barato; plataforma 0,4 % + 4x1000."""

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
        eq = motor.calcular_maker(1000, 3500, tc)
        self.assertAlmostEqual(eq.ganancia_neta, 0.0, places=9)
        self.assertEqual(eq.veredicto, "EQUILIBRIO")
        self.assertAlmostEqual(eq.tasa_compra_max, tc)
        malo = motor.calcular_maker(1000, 3500, 3600)
        self.assertAlmostEqual(malo.tasa_venta_min, 3600 * 1.004 / 0.996)
        self.assertEqual(malo.veredicto, "PIERDE")

    def test_validacion(self):
        for args in ((0, 1, 1), (1, 0, 1), (1, 1, 0), (1, 1, 1, 100), (1, 1, 1, -1), (1, 1, 1, 0.4, 100)):
            with self.assertRaises(ValueError):
                motor.calcular_maker(*args)


if __name__ == "__main__":
    unittest.main()
