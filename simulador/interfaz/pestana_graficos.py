"""Pestaña «5 · Gráficos»: cuatro gráficos propios dibujados en tkinter Canvas."""

from __future__ import annotations

from tkinter import ttk

from ..graficos import AZUL, PALETA, ROJO, GraficoApilado, GraficoBarras, GraficoCascada, GraficoLineas
from ..motor import fmt_num, fmt_pct


class GraficosMixin:
    """Gráficos de neto, precios contra equilibrio, costos por operación y cascada total."""

    def _tab_graficos(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="5 · Gráficos")
        self.tab_graficos = tab
        ttk.Label(tab, text="Sus resultados en gráficos", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", text=(
            "Pase el mouse sobre barras y puntos para ver los números. Los gráficos se ajustan al tamaño "
            "de la ventana.")).pack(anchor="w")
        self.nb_graf = ttk.Notebook(tab)
        self.nb_graf.pack(fill="both", expand=True, pady=(8, 0))

        def nuevo(clase, titulo, sub, nombre, **kw):
            marco = ttk.Frame(self.nb_graf)
            g = clase(marco, titulo=titulo, subtitulo=sub, **kw)
            g.pack(fill="both", expand=True)
            self.nb_graf.add(marco, text=nombre)
            return g

        self.g_barras = nuevo(GraficoBarras, "¿Cuánto ganó o perdió cada operación? (COP)",
                              "Verde = ganó, rojo = perdió, ya descontados todos los costos. La línea negra es cero.",
                              "Ganancia por operación")
        self.g_lineas = nuevo(GraficoLineas, "Precio de compra, de venta y mínimo para no perder",
                              "COP por USDT. Si el punto naranja (venta) queda debajo de la línea roja (mínimo), "
                              "la operación pierde.",
                              "Precios vs. mínimo", formato_y=lambda v: fmt_num(v, 0))
        self.g_apilado = nuevo(GraficoApilado, "¿En qué se fue la plata? Costos por operación (COP)",
                               "Cada barra suma los cobros de una operación, separados por concepto.",
                               "Costos por operación")
        self.g_cascada = nuevo(GraficoCascada, "De la subida del precio al resultado final (todas las operaciones)",
                               "Verde: lo que aportó el movimiento del precio. Rojo: cada costo. Azul: lo que queda.",
                               "Resumen en cascada")
        self.graficos = (self.g_barras, self.g_lineas, self.g_apilado, self.g_cascada)

    def _actualizar_graficos(self):
        rs, res = self.resultados, self.resumen
        et = [f"#{r.indice}" for r in rs]
        self.g_barras.set_datos(et, [r.neto_cop for r in rs], tips=[
            f"Compró a {fmt_num(r.operacion.precio_compra, 2)} y vendió a {fmt_num(r.operacion.precio_venta, 2)}\n"
            f"Mínimo para no perder: {fmt_num(r.ps_min, 2)}\n"
            f"Resultado: {fmt_pct(r.neto_pct, 3, True)}" for r in rs])
        self.g_lineas.set_datos(et, [
            ("Compro a", [r.operacion.precio_compra for r in rs], AZUL, ()),
            ("Vendo a", [r.operacion.precio_venta for r in rs], "#e08a1e", ()),
            ("Mínimo para no perder", [r.ps_min for r in rs], ROJO, (6, 3)),
            ("Venta con ganancia mínima", [r.ps_objetivo for r in rs], "#7b4fc0", (2, 3)),
        ])
        conceptos = list(rs[0].costos())
        self.g_apilado.set_datos(et, [(k, [r.costos()[k] for r in rs], PALETA[i % len(PALETA)])
                                      for i, k in enumerate(conceptos)])
        pasos = [("Movimiento del precio", res.movimiento_total)]
        pasos += [(k, -v) for k, v in res.costos_totales.items() if v > 0.5]
        self.g_cascada.set_datos(pasos, "Resultado")
