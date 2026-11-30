"""Pestaña «4 · Resultados»: resumen en tarjetas, tabla, detalle por operación, conclusiones e informe."""

from __future__ import annotations

from tkinter import filedialog, messagebox, ttk

from .. import exportar, motor
from ..motor import fmt_cop, fmt_num, fmt_pct
from .comun import (COLOR_VEREDICTO, ROJO, TEXTO, TEXTO_VEREDICTO, VERDE, Tarjeta, escribir,
                    texto_lectura)
from .textos import AVISO_EDUCATIVO, AVISO_P2P


class ResultadosMixin:
    """Muestra el análisis de la última simulación y lo exporta."""

    def _tarjetas_resumen(self, master) -> dict[str, Tarjeta]:
        """Fila de 4 tarjetas con el resumen (se usa en Inicio y en Resultados)."""
        fila = ttk.Frame(master)
        for c in range(4):
            fila.columnconfigure(c, weight=1, uniform="k")
        tarjetas = {
            "neto": Tarjeta(fila, "Resultado total", "Suma de lo ganado y perdido en todas las operaciones, "
                                                     "después de todos los costos."),
            "conteo": Tarjeta(fila, "Operaciones", "Cuántas ganan, cuántas quedan igual y cuántas pierden."),
            "costo": Tarjeta(fila, "Lo que más le cobra", "El costo que más dinero le quitó en total."),
            "cupo": Tarjeta(fila, "Cupo exento de 4x1000 usado", "Cuánto del cupo mensual exento de 4x1000 "
                                                                  "queda usado tras estas operaciones (solo "
                                                                  "los débitos lo consumen) y el margen "
                                                                  "mínimo si el cupo se agota."),
        }
        for c, tj in enumerate(tarjetas.values()):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0))
        fila.tarjetas = tarjetas
        return fila

    def _llenar_tarjetas(self, tarjetas: dict[str, Tarjeta]):
        res, p = self.resumen, self.params_usados
        total_costos = sum(res.costos_totales.values())
        tarjetas["neto"].poner(fmt_cop(res.neto_total, signo=True),
                               f"{fmt_pct(res.neto_pct_total, 3, True)} sobre {fmt_cop(res.capital_total)} "
                               f"invertidos", VERDE if res.neto_total > 0 else ROJO)
        tarjetas["conteo"].poner(f"{res.n_gana} ✓  {res.n_equilibrio} =  {res.n_pierde} ✗",
                                 f"{res.n_gana} ganan · {res.n_equilibrio} quedan igual · {res.n_pierde} pierden")
        dom = res.cobro_dominante
        valor_dom = res.costos_totales.get(dom, 0.0)
        tarjetas["costo"].poner(dom, f"{fmt_cop(valor_dom)} ({fmt_num(100 * valor_dom / total_costos, 0)} % "
                                     f"de {fmt_cop(total_costos)} en costos)" if total_costos else "sin costos")
        tope = p.tope_exento_cop
        usado = min(res.acumulado_final, tope) if tope else 0
        agotado = bool(motor.aviso_cupo_gmf(res, p))
        margen = (f"Margen mínimo si el cupo se agota: {fmt_pct(res.margen_min_sin_cupo_pct_prom, 2)} "
                  f"(≈ {fmt_cop(res.spread_min_sin_cupo_prom, 2)}/USDT)")
        tarjetas["cupo"].poner(f"{fmt_num(100 * usado / tope, 0)} %" if tope else "Sin cupo",
                               f"{fmt_cop(usado)} de {fmt_cop(tope)}" +
                               (f"; se agotó en la operación #{res.cupo_agotado_en}" if res.cupo_agotado_en else "")
                               + f"\n{margen}",
                               ROJO if agotado else TEXTO)

    def _tab_resultados(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="4 · Resultados")
        self.tab_analisis = tab
        self.estados_usados: dict[str, dict] = {}

        cab = ttk.Frame(tab)
        cab.pack(fill="x")
        ttk.Label(cab, text="¿Cómo le fue?", style="Seccion.TLabel").pack(side="left")
        ttk.Button(cab, text="Guardar resumen (.md)", command=self.exportar_md).pack(side="right")
        ttk.Button(cab, text="Guardar tabla para Excel (.csv)", command=self.exportar_csv).pack(side="right", padx=8)
        self.var_n_adv = ttk.Label(tab, style="Adv.TLabel", text="")
        self.var_n_adv.pack(anchor="w")

        self.fila_kpi_res = self._tarjetas_resumen(tab)
        self.fila_kpi_res.pack(fill="x", pady=(6, 8))
        self.lbl_aviso_tope_res = ttk.Label(tab, style="Aviso.TLabel", text="", wraplength=1150, justify="left")
        self.lbl_aviso_cupo_res = ttk.Label(tab, style="Aviso.TLabel", text="", wraplength=1150, justify="left",
                                            foreground=ROJO)

        panel = ttk.PanedWindow(tab, orient="vertical")
        panel.pack(fill="both", expand=True)
        self._panel_resultados = panel

        arriba = ttk.PanedWindow(panel, orient="horizontal")
        izq = ttk.LabelFrame(arriba, text="Operaciones (haga clic en una para ver su detalle)", padding=4)
        cols = ("n", "compra", "venta", "capital", "neto", "pct", "eq", "ver")
        self.tree = ttk.Treeview(izq, columns=cols, show="headings", height=11, selectmode="browse")
        for c, t, w in (("n", "#", 52), ("compra", "Compro a", 80), ("venta", "Vendo a", 80),
                        ("capital", "Invertido", 105), ("neto", "Gano / pierdo", 105), ("pct", "%", 70),
                        ("eq", "Vender mín.", 85), ("ver", "Resultado", 90)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("n", "ver") else "e", stretch=c == "ver")
        for v, color in COLOR_VEREDICTO.items():
            self.tree.tag_configure(v, foreground=color)
        self.tree.tag_configure("total", font=("Segoe UI", 10, "bold"), background="#f3f4f6")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._ir_a_desglose)
        arriba.add(izq, weight=3)

        der = ttk.LabelFrame(arriba, text="Detalle de la operación", padding=4)
        self.lbl_detalle_titulo = ttk.Label(der, text="Seleccione una operación.", style="Negrita.TLabel")
        self.lbl_detalle_titulo.pack(anchor="w", padx=4, pady=(0, 4))
        self.tree_detalle = ttk.Treeview(der, columns=("concepto", "valor"), show="headings", height=11)
        self.tree_detalle.heading("concepto", text="Concepto")
        self.tree_detalle.heading("valor", text="Valor")
        self.tree_detalle.column("concepto", width=300, anchor="w", stretch=True)
        self.tree_detalle.column("valor", width=220, anchor="e", stretch=False)
        self.tree_detalle.tag_configure("clave", font=("Segoe UI", 10, "bold"))
        for v, color in COLOR_VEREDICTO.items():
            self.tree_detalle.tag_configure(v, foreground=color, font=("Segoe UI", 10, "bold"))
        self.tree_detalle.pack(fill="both", expand=True)
        arriba.add(der, weight=2)
        panel.add(arriba, weight=3)

        abajo = ttk.Notebook(panel)
        self.txt_conclusiones = texto_lectura(abajo, alto=8)
        abajo.add(self.txt_conclusiones, text="Conclusiones")
        self.txt = texto_lectura(abajo, alto=8, tabs=("330p",))
        abajo.add(self.txt, text="Informe completo")
        self.nb_resultados = abajo
        panel.add(abajo, weight=2)
        escribir(self.txt_conclusiones, "Pulse «Calcular» para ver las conclusiones.")
        escribir(self.txt, "Pulse «Calcular» para ver el informe completo.")

    def _mostrar_analisis(self):
        """Llena tarjetas, tabla, detalle, conclusiones e informe completo."""
        rs, res, p = self.resultados, self.resumen, self.params_usados
        n_adv = len(motor.parametros_con_advertencia(p, self.estados_usados))
        self.var_n_adv.configure(text=f"⚠ {n_adv} datos de la configuración son estimados o sin verificar: "
                                      "tome los resultados como orientativos.")
        self._llenar_tarjetas(self.fila_kpi_res.tarjetas)
        aviso_cupo = motor.aviso_cupo_gmf(res, p)
        self.lbl_aviso_cupo_res.configure(text=aviso_cupo)
        if aviso_cupo:
            self.lbl_aviso_cupo_res.pack(fill="x", pady=(0, 8), before=self._panel_resultados)
        else:
            self.lbl_aviso_cupo_res.pack_forget()
        aviso = motor.aviso_tope_movimientos(res)
        self.lbl_aviso_tope_res.configure(text=aviso)
        if aviso:
            self.lbl_aviso_tope_res.pack(fill="x", pady=(0, 8), before=self._panel_resultados)
        else:
            self.lbl_aviso_tope_res.pack_forget()

        self.tree.delete(*self.tree.get_children())
        for r in rs:
            self.tree.insert("", "end", iid=f"op{r.indice}", tags=(r.veredicto,), values=(
                r.indice, fmt_num(r.operacion.precio_compra, 2), fmt_num(r.operacion.precio_venta, 2),
                fmt_cop(r.capital), fmt_cop(r.neto_cop, signo=True), fmt_pct(r.neto_pct, 2, True),
                fmt_num(r.ps_min, 2), TEXTO_VEREDICTO[r.veredicto]))
        self.tree.insert("", "end", iid="total", tags=("total",), values=(
            "Total", "", "", fmt_cop(res.capital_total), fmt_cop(res.neto_total, signo=True),
            fmt_pct(res.neto_pct_total, 2, True), "", f"{res.n_gana} ✓ {res.n_equilibrio} = {res.n_pierde} ✗"))
        self._mostrar_detalle(res.mejor)

        partes = []
        for a in (aviso_cupo, aviso):
            if a:
                partes.append((a + "\n", ("adv",)))
        ya_mostrados = {a.lstrip("⚠ ") for a in (aviso_cupo, aviso) if a}
        for linea in motor.generar_conclusiones(rs, res, p).splitlines():
            linea = linea.lstrip("- ")
            if linea not in ya_mostrados:  # los avisos ya van arriba, destacados
                partes.append(("• " + linea + "\n", ("vineta",)))
        escribir(self.txt_conclusiones, partes)
        self._escribir_informe()

    def _mostrar_detalle(self, r: motor.ResultadoOperacion):
        """Desglose línea por línea de una operación en el panel derecho."""
        self.lbl_detalle_titulo.configure(
            text=f"Operación #{r.indice}: {TEXTO_VEREDICTO[r.veredicto]} ({fmt_cop(r.neto_cop, signo=True)})",
            foreground=COLOR_VEREDICTO[r.veredicto])
        self.tree_detalle.delete(*self.tree_detalle.get_children())
        claves = {"Neto COP (N - C)", "Neto %", "Punto de equilibrio (venta mínima)", "Costos totales"}
        for k, v in motor.lineas_desglose(r):
            tags = (r.veredicto,) if k in ("Veredicto", "Neto COP (N - C)", "Neto %") else (
                ("clave",) if k in claves else ())
            self.tree_detalle.insert("", "end", values=(k, v), tags=tags)

    def _escribir_informe(self):
        """Informe completo: totales, costos por concepto, desglose de cada operación y avisos."""
        rs, res, p = self.resultados, self.resumen, self.params_usados
        total_costos = sum(res.costos_totales.values())
        t = self.txt
        t.configure(state="normal")
        t.delete("1.0", "end")

        def w(s, *tags):
            t.insert("end", s, tags)

        def par(k, v, *tags):
            w(f"  {k}\t", "concepto")
            w(v + "\n", "valor", *tags)

        for aviso in (motor.aviso_cupo_gmf(res, p), motor.aviso_tope_movimientos(res)):
            if aviso:
                w(aviso + "\n", "adv")
        w("Conclusiones automáticas\n", "h1")
        w(motor.generar_conclusiones(rs, res, p) + "\n")
        w("Totales\n", "h1")
        par("Dinero invertido (suma de las compras)", fmt_cop(res.capital_total))
        par("Lo que aportó el movimiento del precio", fmt_cop(res.movimiento_total, signo=True))
        par("Costos totales", fmt_cop(total_costos))
        par("Resultado total", fmt_cop(res.neto_total, signo=True), "GANA" if res.neto_total > 0 else "PIERDE")
        par("Resultado % sobre lo invertido", fmt_pct(res.neto_pct_total, 3, True))
        par("Ganan / quedan igual / pierden", f"{res.n_gana} / {res.n_equilibrio} / {res.n_pierde}")
        par(f"Superan el equilibrio + colchón ({fmt_num(p.colchon_cop, 0)} COP)", f"{res.n_con_colchon} de {len(rs)}")
        par("Mejor operación", f"#{res.mejor.indice}: {fmt_cop(res.mejor.neto_cop, signo=True)} "
                               f"({fmt_pct(res.mejor.neto_pct, 3, True)})", "GANA")
        par("Peor operación", f"#{res.peor.indice}: {fmt_cop(res.peor.neto_cop, signo=True)} "
                              f"({fmt_pct(res.peor.neto_pct, 3, True)})", "PIERDE")
        par("Subida mínima necesaria (mín. / prom. / máx.)",
            f"{fmt_num(res.spread_min_min, 2)} / {fmt_num(res.spread_min_prom, 2)} / "
            f"{fmt_num(res.spread_min_max, 2)} COP")
        par("Cupo exento usado", f"{fmt_cop(min(res.acumulado_final, p.tope_exento_cop))} de "
                                 f"{fmt_cop(p.tope_exento_cop)} (débitos del mes: {fmt_cop(res.acumulado_final)})")
        par("Subida mínima con el cupo agotado (% y COP)",
            f"{fmt_pct(res.margen_min_sin_cupo_pct_prom, 2)} · {fmt_num(res.spread_min_sin_cupo_prom, 2)} COP "
            f"por USDT (máx. {fmt_num(res.spread_min_sin_cupo_max, 2)})")
        w("Costos por concepto (todas las operaciones)\n", "h1")
        for k, v in sorted(res.costos_totales.items(), key=lambda kv: kv[1], reverse=True):
            par(k, f"{fmt_cop(v)}  ({fmt_num(100 * v / total_costos if total_costos else 0.0, 1)} %)")
        w("Desglose por operación\n", "h1")
        for r in rs:
            marca = f"op{r.indice}"
            t.mark_set(marca, "end-1c")
            t.mark_gravity(marca, "left")
            w(f"Operación #{r.indice}: {r.veredicto}\n", "h2", r.veredicto)
            for k, v in motor.lineas_desglose(r):
                par(k, v, *((r.veredicto,) if k in ("Veredicto", "Neto COP (N - C)", "Neto %") else ()))
        w("Datos de la configuración con advertencia\n", "h1")
        for a in motor.parametros_con_advertencia(p, self.estados_usados):
            w(f"  ⚠ {a}\n", "adv")
        w("\n" + AVISO_P2P + "\n" + AVISO_EDUCATIVO + "\n", "nota")
        t.configure(state="disabled")

    def _ir_a_desglose(self, _e=None):
        """Al elegir una fila: muestra su detalle y ubica su desglose en el informe completo."""
        sel = self.tree.selection()
        if not sel or not sel[0].startswith("op"):
            return
        indice = int(sel[0][2:])
        self._mostrar_detalle(self.resultados[indice - 1])
        self.txt.see("end")
        self.txt.see(sel[0])

    # ============================================================ Exportación
    def _sin_analisis(self) -> bool:
        if self.resultados:
            return False
        if self.smoke:
            raise RuntimeError("No hay análisis para exportar.")
        messagebox.showinfo("Guardar", "Primero pulse «Calcular».", parent=self)
        return True

    def exportar_csv(self, ruta: str | None = None) -> str | None:
        """Guarda el detalle por operación en CSV (separador ';', compatible con Excel en español)."""
        if self._sin_analisis():
            return None
        ruta = ruta or filedialog.asksaveasfilename(
            parent=self, title="Guardar tabla para Excel", defaultextension=".csv",
            initialfile="analisis_operaciones.csv", filetypes=[("CSV", "*.csv")])
        if not ruta:
            return None
        try:
            exportar.exportar_csv(ruta, self.resultados, self.resumen)
        except OSError as e:
            self._error("No se pudo guardar", str(e))
            return None
        self._estado(f"Tabla guardada: {ruta}")
        return ruta

    def exportar_md(self, ruta: str | None = None) -> str | None:
        """Guarda un resumen legible en Markdown."""
        if self._sin_analisis():
            return None
        ruta = ruta or filedialog.asksaveasfilename(
            parent=self, title="Guardar resumen", defaultextension=".md",
            initialfile="resumen_analisis.md", filetypes=[("Markdown", "*.md")])
        if not ruta:
            return None
        try:
            exportar.exportar_md(ruta, self.resultados, self.resumen, self.params_usados, self.estados_usados)
        except OSError as e:
            self._error("No se pudo guardar", str(e))
            return None
        self._estado(f"Resumen guardado: {ruta}")
        return ruta

