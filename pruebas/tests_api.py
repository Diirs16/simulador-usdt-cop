"""Pruebas unitarias del parseo y los cálculos P2P de ``api.py`` con respuestas simuladas (sin red).

Ejecutar con:  python -I -m unittest tests.tests_api -v  (desde la raíz)
"""

import unittest

from simulador import api
from simulador.api import (AnuncioP2P, ErrorConsulta, LimitadorConsultas, calcular_resumen_p2p,
                 consultar_p2p, decodificar_json, filtrar_anuncios, ordenar_anuncios,
                 parsear_respuesta_p2p, respuesta_p2p_ejemplo)


def anuncio(precio, minimo=0.0, maximo=0.0, disp=100.0, fin=0.99):
    """Anuncio mínimo para pruebas."""
    return AnuncioP2P(precio=precio, minimo_cop=minimo, maximo_cop=maximo, disponible_usdt=disp,
                      comerciante="x", finalizacion=fin)


class TransporteFalso:
    """Simula el endpoint: ``respuestas`` mapea (tradeType, identificador) -> dict o excepción."""

    def __init__(self, respuestas, defecto=None):
        self.respuestas, self.defecto, self.cuerpos = respuestas, defecto, []

    def __call__(self, cuerpo, _timeout):
        self.cuerpos.append(cuerpo)
        ident = cuerpo["payTypes"][0] if cuerpo["payTypes"] else None
        r = self.respuestas.get((cuerpo["tradeType"], ident), self.defecto)
        if isinstance(r, Exception):
            raise r
        if r is None:
            return {"code": "000000", "data": [], "total": 0, "success": True}
        return r


def consultar(*a, **kw):
    """``consultar_p2p`` sin limitador ni pausas (pruebas rápidas)."""
    kw.setdefault("limitador", None)
    kw.setdefault("pausa_s", 0)
    return consultar_p2p(*a, **kw)


class TestParseo(unittest.TestCase):
    def test_respuesta_real_simulada(self):
        anuncios, total, desc, avisos = parsear_respuesta_p2p(respuesta_p2p_ejemplo("BUY"), "BUY")
        self.assertEqual((total, desc, avisos), (6, 0, []))
        a = anuncios[0]
        self.assertEqual((a.precio, a.minimo_cop, a.maximo_cop, a.disponible_usdt), (3463.0, 100000, 5e6, 1000))
        self.assertEqual(a.comerciante, "Comerciante1")
        self.assertAlmostEqual(a.finalizacion, 0.99)
        self.assertTrue(a.es_comerciante)
        self.assertEqual(a.tipo_anunciante, "SELL")
        self.assertEqual(a.metodos, ("Nequi",))

    def test_cero_anuncios(self):
        anuncios, total, _, _ = parsear_respuesta_p2p({"code": "000000", "data": [], "total": 0}, "BUY")
        self.assertEqual((anuncios, total), ([], 0))
        anuncios, total, _, _ = parsear_respuesta_p2p({"code": "000000", "data": None}, "BUY")
        self.assertEqual((anuncios, total), ([], 0))

    def test_json_invalido(self):
        with self.assertRaises(ErrorConsulta):
            decodificar_json(b"<html>Access denied</html>")
        with self.assertRaises(ErrorConsulta):
            decodificar_json(b"\xff\xfe")
        self.assertEqual(decodificar_json(b'{"a": 1}'), {"a": 1})

    def test_formato_inesperado_y_codigo_error(self):
        for datos in ([], "texto", None, {"code": "000000", "data": {"x": 1}}):
            with self.assertRaises(ErrorConsulta):
                parsear_respuesta_p2p(datos, "BUY")
        with self.assertRaisesRegex(ErrorConsulta, "code=100001"):
            parsear_respuesta_p2p({"code": "100001", "message": "bloqueado", "data": None}, "BUY")

    def test_anuncios_mal_formados_se_descartan(self):
        datos = respuesta_p2p_ejemplo("SELL", [3460, 3455])
        datos["data"].append({"adv": {"price": "abc"}})
        datos["data"].append({"sin_adv": 1})
        anuncios, _, desc, avisos = parsear_respuesta_p2p(datos, "SELL")
        self.assertEqual((len(anuncios), desc), (2, 2))
        self.assertTrue(avisos)

    def test_aviso_si_cambia_semantica(self):
        # Petición BUY con anuncios cuyo adv.tradeType es BUY (debería ser SELL).
        _, _, _, avisos = parsear_respuesta_p2p(respuesta_p2p_ejemplo("SELL"), "BUY")
        self.assertTrue(any("semántica" in a for a in avisos))


class TestFiltrosYOrden(unittest.TestCase):
    def test_filtro_monto(self):
        ads = [anuncio(1, 0, 400_000), anuncio(2, 600_000, 0), anuncio(3, 100_000, 1_000_000),
               anuncio(4, 500_000, 500_000)]
        self.assertEqual([a.precio for a in filtrar_anuncios(ads, 500_000)], [3, 4])
        self.assertEqual(len(filtrar_anuncios(ads, None)), 4)

    def test_filtro_finalizacion(self):
        ads = [anuncio(1, fin=0.95), anuncio(2, fin=0.949), anuncio(3, fin=None)]
        self.assertEqual([a.precio for a in filtrar_anuncios(ads, finalizacion_min_pct=95)], [1])

    def test_orden_por_lado(self):
        ads = [anuncio(3465), anuncio(3463), anuncio(3470)]
        self.assertEqual([a.precio for a in ordenar_anuncios(ads, "compra")], [3463, 3465, 3470])
        self.assertEqual([a.precio for a in ordenar_anuncios(ads, "venta")], [3470, 3465, 3463])

    def test_cuerpo_busqueda(self):
        c = api.cuerpo_busqueda_p2p("BUY", "BancolombiaSA", 500_000, True)
        self.assertEqual((c["fiat"], c["asset"], c["tradeType"]), ("COP", "USDT", "BUY"))
        self.assertEqual((c["payTypes"], c["transAmount"], c["publisherType"]),
                         (["BancolombiaSA"], "500000", "merchant"))
        self.assertEqual(api.cuerpo_busqueda_p2p("SELL")["payTypes"], [])


class TestCalculos(unittest.TestCase):
    def setUp(self):
        self.compra = ordenar_anuncios([anuncio(p, disp=d) for p, d in
                                        ((3463, 100), (3464, 50), (3466, 10), (3468, 20), (3470, 5),
                                         (3480, 1000))], "compra")
        self.venta = ordenar_anuncios([anuncio(p, disp=10) for p in (3460, 3456, 3455, 3450, 3448)],
                                      "venta")

    def test_resumen_completo(self):
        r = calcular_resumen_p2p(self.compra, self.venta, spot_bid=3459, spot_ask=3460, trm=3498.46)
        self.assertEqual((r.compra.mejor, r.compra.mediana, r.compra.n_mediana, r.compra.n), (3463, 3466, 5, 6))
        self.assertEqual((r.venta.mejor, r.venta.mediana), (3460, 3455))
        self.assertAlmostEqual(r.compra.profundidad_usdt, 1185)
        self.assertAlmostEqual(r.compra.profundidad_cop,
                               3463 * 100 + 3464 * 50 + 3466 * 10 + 3468 * 20 + 3470 * 5 + 3480 * 1000)
        self.assertAlmostEqual(r.spread_cop, -3)
        self.assertAlmostEqual(r.spread_pct, -3 / 3463)
        self.assertAlmostEqual(r.spread_mediana_cop, 3455 - 3466)
        comp = {k: (d, f) for k, d, f in r.comparaciones}
        self.assertAlmostEqual(comp["Compra P2P (mejor) − ask spot"][0], 3)
        self.assertAlmostEqual(comp["Compra P2P (mejor) − ask spot"][1], 3 / 3460)
        self.assertAlmostEqual(comp["Venta P2P (mejor) − bid spot"][0], 1)
        self.assertAlmostEqual(comp["Compra P2P (mejor) − TRM"][0], 3463 - 3498.46)
        self.assertAlmostEqual(comp["Venta P2P (mejor) − TRM"][1], (3460 - 3498.46) / 3498.46)

    def test_mediana_con_menos_de_cinco(self):
        r = calcular_resumen_p2p(self.compra[:2], [])
        self.assertEqual((r.compra.mediana, r.compra.n_mediana), (3463.5, 2))
        self.assertIsNone(r.venta)
        self.assertIsNone(r.spread_cop)
        self.assertEqual(r.comparaciones, [])

    def test_sin_anuncios(self):
        r = calcular_resumen_p2p([], [], 3459, 3460, 3498)
        self.assertIsNone(r.compra)
        self.assertIsNone(r.venta)
        self.assertEqual(r.comparaciones, [])


class TestConsultaSimulada(unittest.TestCase):
    def test_exito_ambos_lados(self):
        t = TransporteFalso({}, defecto=None)
        t.respuestas = {("BUY", "Nequi"): respuesta_p2p_ejemplo("BUY"),
                        ("SELL", "Nequi"): respuesta_p2p_ejemplo("SELL")}
        c = consultar("Nequi", 500_000, transporte=t)
        self.assertTrue(c.ok, c.error)
        self.assertEqual(c.identificador, "Nequi")
        self.assertEqual(c.compra.anuncios[0].precio, 3463.0)
        self.assertEqual(c.venta.anuncios[0].precio, 3460.0)
        self.assertEqual([x["tradeType"] for x in t.cuerpos], ["BUY", "SELL"])
        self.assertEqual(t.cuerpos[0]["transAmount"], "500000")

    def test_mejores_n(self):
        precios = [3463 + i for i in range(15)]
        t = TransporteFalso({("BUY", None): respuesta_p2p_ejemplo("BUY", precios),
                             ("SELL", None): respuesta_p2p_ejemplo("SELL")})
        c = consultar("Todos", 500_000, n=10, transporte=t)
        self.assertEqual(len(c.compra.anuncios), 10)
        self.assertEqual(c.compra.total, 15)

    def test_cero_anuncios_en_todo(self):
        c = consultar("Daviplata", 500_000, transporte=TransporteFalso({}))
        self.assertFalse(c.ok)
        self.assertIn("0 anuncios", c.error)

    def test_respaldo_identificador_bancolombia(self):
        # El primer candidato da 0; el segundo tiene anuncios: se usa y se avisa.
        primero, segundo = api.METODOS_PAGO["Bancolombia"][:2]
        t = TransporteFalso({("BUY", segundo): respuesta_p2p_ejemplo("BUY"),
                             ("SELL", segundo): respuesta_p2p_ejemplo("SELL")})
        c = consultar("Bancolombia", 500_000, transporte=t)
        self.assertTrue(c.ok)
        self.assertEqual(c.identificador, segundo)
        self.assertTrue(any(primero in a and "0 anuncios" in a for a in c.avisos))
        self.assertEqual(primero, "BancolombiaSA")

    def test_identificadores_davivienda_daviplata(self):
        # Verificados con el endpoint real el 29-nov-2026 (filter-conditions + búsqueda).
        self.assertEqual(api.METODOS_PAGO["Daviplata"][0], "Daviplata")
        self.assertEqual(api.METODOS_PAGO["Davivienda"][0], "DaviviendaSA")
        self.assertGreater(len(api.METODOS_PAGO["Davivienda"]), 1)  # respaldo de candidatos
        from simulador import motor
        self.assertIn(motor.METODO_P2P_PERFIL_DAVIVIENDA, api.METODOS_PAGO)
        t = TransporteFalso({("BUY", "DaviviendaSA"): respuesta_p2p_ejemplo("BUY"),
                             ("SELL", "DaviviendaSA"): respuesta_p2p_ejemplo("SELL")})
        c = consultar("Davivienda", 500_000, transporte=t)
        self.assertTrue(c.ok)
        self.assertEqual(c.identificador, "DaviviendaSA")
        self.assertEqual([b["payTypes"] for b in t.cuerpos], [["DaviviendaSA"]] * 2)
        self.assertFalse(any("reintenta" in a for a in c.avisos))

    def test_respaldo_identificador_davivienda(self):
        primero, segundo = api.METODOS_PAGO["Davivienda"][:2]
        t = TransporteFalso({("BUY", segundo): respuesta_p2p_ejemplo("BUY"),
                             ("SELL", segundo): respuesta_p2p_ejemplo("SELL")})
        c = consultar("Davivienda", 500_000, transporte=t)
        self.assertEqual(c.identificador, segundo)
        self.assertTrue(any(primero in a for a in c.avisos))

    def test_error_de_red_no_reintenta_y_no_lanza(self):
        t = TransporteFalso({}, defecto=ErrorConsulta("Sin conexión o DNS: prueba"))
        c = consultar("Bancolombia", 500_000, transporte=t)
        self.assertFalse(c.ok)
        self.assertIn("Sin conexión", c.error)
        self.assertEqual(len(t.cuerpos), 2)  # un solo candidato: no tiene sentido reintentar

    def test_json_invalido_en_transporte(self):
        def transporte(_c, _t):
            return decodificar_json(b"<html>captcha</html>")
        c = consultar("Nequi", 500_000, transporte=transporte)
        self.assertFalse(c.ok)
        self.assertIn("JSON", c.error)

    def test_excepcion_inesperada(self):
        def transporte(_c, _t):
            raise RuntimeError("raro")
        c = consultar("Nequi", 500_000, transporte=transporte)
        self.assertFalse(c.ok)
        self.assertIn("inesperado", c.error)

    def test_ningun_anuncio_cumple_monto(self):
        t = TransporteFalso({("BUY", "Nequi"): respuesta_p2p_ejemplo("BUY", maximo_cop=200_000),
                             ("SELL", "Nequi"): respuesta_p2p_ejemplo("SELL")})
        c = consultar("Nequi", 500_000, transporte=t)
        self.assertTrue(c.ok)  # el lado venta sí sirve
        self.assertFalse(c.compra.ok)
        self.assertIn("cumple", c.compra.error)

    def test_metodo_desconocido_y_monto_invalido(self):
        self.assertIn("desconocido", consultar("Efecty", 1, transporte=TransporteFalso({})).error)
        self.assertIn("monto", consultar("Nequi", -5, transporte=TransporteFalso({})).error)


class TestLimitador(unittest.TestCase):
    def test_intervalo_minimo(self):
        reloj = [100.0]
        lim = LimitadorConsultas(10, reloj=lambda: reloj[0])
        self.assertEqual(lim.reservar(), 0)
        reloj[0] = 104
        self.assertAlmostEqual(lim.reservar(), 6)
        reloj[0] = 110
        self.assertEqual(lim.reservar(), 0)

    def test_consulta_bloqueada_por_limitador(self):
        lim = LimitadorConsultas(10, reloj=lambda: 0.0)
        t = TransporteFalso({})
        consultar("Nequi", 1, transporte=t, limitador=lim)
        c = consultar("Nequi", 1, transporte=t, limitador=lim)
        self.assertIn("Espere", c.error)
        self.assertEqual(len(t.cuerpos), 2)  # la segunda consulta no tocó la red

    def test_intervalo_por_defecto(self):
        self.assertGreaterEqual(api.INTERVALO_MIN_P2P_S, 10)
        self.assertEqual(api.LADOS_P2P, {"compra": "BUY", "venta": "SELL"})


if __name__ == "__main__":
    unittest.main()
