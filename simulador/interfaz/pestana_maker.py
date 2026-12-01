"""Pestaña «6 · Maker»: vender USDT por COP y recomprarlos más barato (con 4x1000 y red)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import motor
from ..motor import fmt_cop, fmt_num, fmt_pct
from .comun import (BLANCO, COLOR_VEREDICTO, FUENTE, GRIS, TEXTO_VEREDICTO, Tarjeta, icono_ayuda,
                    leer_numero, num_a_texto)
from .textos import AYUDAS_MAKER

MARCA_COMPARTIDO = "🔗 de Mi configuración"
MARCA_PROPIO = "✎ solo de esta pestaña"

#: Columnas de la tabla: (título, ayuda, tipo). Tipo «e» = campo editable, «r» = resultado.
COLUMNAS_MAKER = (
    ("Capital inicial\n(USDT) ✎", "USDT que pone a la venta como maker. ✎ Solo de esta pestaña.", "e"),
    ("Tasa venta\n(COP/USDT) ✎", "Pesos por USDT a los que vende (su anuncio en «Comprar»). "
                                 "✎ Solo de esta pestaña.", "e"),
    ("COP\nrecibidos", "Capital inicial × tasa de venta. Es dinero que ENTRA (crédito): no paga 4x1000.", "r"),
    ("4x1000\n(COP)", AYUDAS_MAKER["gmf"], "r"),
    ("Tasa compra\n(COP/USDT) ✎", "Pesos por USDT a los que recompra (su anuncio en «Vender»). "
                                  "Menor que la de venta para ganar. ✎ Solo de esta pestaña.", "e"),
    ("USDT\nrecomprados", "Pesos pagados al vendedor (COP recibidos − 4x1000) ÷ tasa de compra.", "r"),
    ("Comisión de\nla plataforma", "USDT recomprados × comisión de la plataforma (0,5 % por defecto: "
                                    "maker 0,25 % en la venta + 0,25 % en la recompra).", "r"),
    ("Capital\nfinal (USDT)", "USDT recomprados − comisión de la plataforma − costo de red (si lo activa).", "r"),
    ("Ganancia\nneta (USDT)", "Capital final − capital inicial.", "r"),
)

#: Variables de «Mi configuración» que el maker lee en vivo.
CAMPOS_COMPARTIDOS = ("gmf_tasa_pct", "gmf_entrada_activo", "uvt", "gmf_exento_uvt",
                      "gmf_acumulado_mes_cop", "usa_red_usdt", "fijo_red_usdt")


class MakerMixin:
    """Calculadora maker en pesos: capital → COP → USDT recomprados, con plataforma, 4x1000 y red."""

    def _tab_maker(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="6 · Maker (COP)")
        self.tab_maker = tab
        ttk.Label(tab, text="Calculadora como maker", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=1150, justify="left", text=(
            "Vende USDT a una tasa en pesos, recibe COP y los usa para recomprar USDT a una tasa menor. "
            "Lo que sobra es su ganancia en USDT, ya descontados la comisión de la plataforma, el 4x1000 "
            "de la recompra y, si lo activa, el costo de red. Es independiente de las operaciones de "
            "«Mis operaciones»: allí compra primero; aquí vende primero.")).pack(anchor="w")

        self.var_mk_capital = tk.StringVar(value="200")
        self.var_mk_venta = tk.StringVar(value="3.520")
        self.var_mk_compra = tk.StringVar(value="3.480")
        self.var_mk_comision = tk.StringVar(value=self._comision_maker_defecto())
        self.var_mk_gmf = tk.StringVar(value="0,4")
        self.var_mk_enlazar = tk.BooleanVar(value=True)
        self.var_mk_cupo = tk.StringVar()
        self.var_mk_red = tk.StringVar()
        self.var_mk_marca_gmf = tk.StringVar()
        self.mk_resultado: motor.ResultadoMaker | None = None
        self._panel_maker(tab)

        tabla = ttk.Frame(tab, style="Tarjeta.TFrame", padding=(10, 8))
        tabla.pack(anchor="w", pady=10, fill="x")
        for c, (titulo, ayuda, _tipo) in enumerate(COLUMNAS_MAKER):
            tabla.columnconfigure(c, weight=1, uniform="mk")
            cab = tk.Frame(tabla, background=BLANCO)
            cab.grid(row=0, column=c, padx=4, pady=(0, 6))
            tk.Label(cab, text=titulo, font=(FUENTE, 9, "bold"), background=BLANCO).pack(side="left")
            icono_ayuda(cab, ayuda).pack(side="left", padx=(3, 0))
        variables = {0: self.var_mk_capital, 1: self.var_mk_venta, 4: self.var_mk_compra}
        self.mk_celdas: dict[int, tk.Label] = {}
        for c, (_t, _a, tipo) in enumerate(COLUMNAS_MAKER):
            if tipo == "e":
                ttk.Entry(tabla, textvariable=variables[c], width=12, justify="right").grid(
                    row=1, column=c, padx=4, pady=2, sticky="ew")
            else:
                lab = tk.Label(tabla, text="—", background=BLANCO, anchor="e",
                               font=(FUENTE, 10, "bold" if c == 8 else "normal"))
                lab.grid(row=1, column=c, padx=4, pady=2, sticky="ew")
                self.mk_celdas[c] = lab

        opciones = ttk.Frame(tab)
        opciones.pack(fill="x")
        ttk.Button(opciones, text="▶ Calcular", style="Accion.TButton",
                   command=self.calcular_maker).pack(side="left")

        tarjetas = ttk.Frame(tab)
        tarjetas.pack(fill="x", pady=(14, 0))
        for c in range(5):
            tarjetas.columnconfigure(c, weight=1, uniform="mkt")
        self.tj_mk = {
            "ganancia": Tarjeta(tarjetas, "Ganancia neta", "Capital final − capital inicial, en USDT."),
            "pct": Tarjeta(tarjetas, "Retorno", "Ganancia neta ÷ capital inicial."),
            "compra_max": Tarjeta(tarjetas, "Recomprar a máximo", "Tasa de compra más alta con la que "
                                  "todavía no pierde (equilibrio)."),
            "venta_min": Tarjeta(tarjetas, "Vender a mínimo", "Tasa de venta más baja con la que todavía "
                                 "no pierde, con su tasa de compra."),
            "dif_min": Tarjeta(tarjetas, "Diferencia mínima venta−recompra",
                               "Diferencia mínima venta−recompra para no perder: cuánto más barata que la "
                               "venta debe ser la recompra, con el cupo exento que le queda y con el cupo "
                               "agotado (4x1000 completo)."),
        }
        for c, tj in enumerate(self.tj_mk.values()):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0))
            tj.lbl_detalle.configure(wraplength=195)  # cinco tarjetas por fila

        self.var_mk_flujo = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.var_mk_flujo, wraplength=1150, justify="left").pack(
            fill="x", pady=(10, 0))
        self.var_mk_nota = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.var_mk_nota, style="Adv.TLabel", wraplength=1150,
                  justify="left").pack(fill="x", pady=(4, 0))
        ttk.Label(tab, style="Nota.TLabel", wraplength=1150, justify="left", text=(
            "Educativo, no es asesoría financiera. Incluye la comisión de la plataforma, el 4x1000 de la "
            "recompra (con el cupo exento si usa los datos de «Mi configuración») y, si lo activa, el costo "
            "de red. No incluye slippage ni la comisión del exchange spot; use «Mi configuración» y «Mis "
            "operaciones» para el análisis completo de compra → venta.")).pack(fill="x", pady=(6, 0))

        for var in (self.var_mk_capital, self.var_mk_venta, self.var_mk_compra, self.var_mk_comision,
                    self.var_mk_gmf):
            var.trace_add("write", lambda *_a: self._maker_en_vivo())
        self.var_mk_enlazar.trace_add("write", lambda *_a: self._maker_sincronizar())
        for nombre in CAMPOS_COMPARTIDOS:
            self.vars_param[nombre].trace_add("write", lambda *_a: self._maker_sincronizar())
        self._maker_sincronizar()

    def _panel_maker(self, tab):
        """Panel «Qué comparte con «Mi configuración»» con las marcas 🔗 / ✎ de cada dato."""
        panel = ttk.LabelFrame(tab, text="Qué comparte con «Mi configuración»", padding=(12, 6, 12, 8))
        panel.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(panel, variable=self.var_mk_enlazar, text=(
            "Usar 4x1000, UVT, cupo exento y dinero ya movido de «Mi configuración»")).grid(
            row=0, column=0, columnspan=4, sticky="w")

        ttk.Label(panel, text="4x1000 (%)").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_mk_gmf = ttk.Entry(panel, textvariable=self.var_mk_gmf, width=7, justify="right")
        self.ent_mk_gmf.grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(panel, textvariable=self.var_mk_marca_gmf, style="Nota.TLabel").grid(row=1, column=2, sticky="w")
        icono_ayuda(panel, AYUDAS_MAKER["gmf"]).grid(row=1, column=3, sticky="w", padx=4)
        ttk.Label(panel, textvariable=self.var_mk_cupo, style="Nota.TLabel").grid(
            row=1, column=4, sticky="w", padx=(12, 0))

        ttk.Checkbutton(panel, variable=self.vars_param["usa_red_usdt"],
                        text="Mover USDT por blockchain").grid(row=2, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Label(panel, text=MARCA_COMPARTIDO, style="Nota.TLabel").grid(row=2, column=2, sticky="w")
        icono_ayuda(panel, AYUDAS_MAKER["red"]).grid(row=2, column=3, sticky="w", padx=4)
        ttk.Label(panel, textvariable=self.var_mk_red, style="Nota.TLabel").grid(
            row=2, column=4, sticky="w", padx=(12, 0))

        ttk.Label(panel, text="Comisión de la plataforma (%)").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Entry(panel, textvariable=self.var_mk_comision, width=7, justify="right").grid(
            row=3, column=1, sticky="w", padx=6)
        ttk.Label(panel, text=MARCA_PROPIO, style="Nota.TLabel").grid(row=3, column=2, sticky="w")
        icono_ayuda(panel, AYUDAS_MAKER["comision"]).grid(row=3, column=3, sticky="w", padx=4)
        ttk.Button(panel, text="Usar la comisión de compra de Mi configuración",
                   command=self._maker_usar_comision).grid(row=3, column=4, sticky="w", padx=(12, 0))
        ttk.Label(panel, style="Nota.TLabel", text=(
            f"{MARCA_PROPIO}: capital inicial, tasa de venta y tasa de compra (tabla de abajo).")).grid(
            row=4, column=0, columnspan=5, sticky="w", pady=(4, 0))

    # ------------------------------------------------------------------ lógica
    def _comision_maker_defecto(self) -> str:
        """Comisión del ciclo (venta + recompra como maker) según las tarifas vigentes guardadas
        (vigilante de comisiones) o las de respaldo verificadas el 2026-12-01: 0,25 % × 2 = 0,5 %."""
        try:
            from .. import comisiones, movimientos
            tarifas = comisiones.VigilanteComisiones(movimientos.BaseMovimientos()).tarifas_vigentes()
        except Exception:  # base dañada o bloqueada: respaldo
            from .. import comisiones
            tarifas = comisiones.TARIFAS_RESPALDO
        return comisiones.fmt_num(tarifas.maker_ciclo_pct, 0)

    def _maker_usar_comision(self):
        """Copia la comisión de la plataforma al comprar de «Mi configuración»."""
        self.var_mk_comision.set(str(self.vars_param["comision_compra_pct"].get()))

    def _maker_compartidos(self) -> tuple[float, float, float]:
        """``(4x1000 %, cupo restante COP, red USDT)`` leídos de «Mi configuración».

        El 4x1000 de la recompra es 0 si «4x1000 al pagar la compra» está desmarcado. Lanza
        ``ValueError`` si algún dato no sirve.
        """
        v = self.vars_param
        gmf = (leer_numero(v["gmf_tasa_pct"].get(), "Tarifa del 4x1000")
               if v["gmf_entrada_activo"].get() else 0.0)
        return gmf, self.cupo_restante_config(), self._maker_red()

    def _maker_red(self) -> float:
        if not self.vars_param["usa_red_usdt"].get():
            return 0.0
        return leer_numero(self.vars_param["fijo_red_usdt"].get(), "Costo de red (USDT)")

    def _maker_sincronizar(self):
        """Aplica el enlace con «Mi configuración» (solo lectura / editable) y recalcula."""
        enlazado = bool(self.var_mk_enlazar.get())
        self.ent_mk_gmf.state(["readonly"] if enlazado else ["!readonly"])
        self.var_mk_marca_gmf.set(MARCA_COMPARTIDO if enlazado else MARCA_PROPIO)
        try:
            red = self._maker_red()
            self.var_mk_red.set(f"Costo de red: {fmt_num(red, 2)} USDT por ciclo" if red
                                else "Operación interna: costo de red = 0")
        except ValueError:
            self.var_mk_red.set("Revise el costo de red en «Mi configuración».")
        if enlazado:
            try:
                gmf, cupo, _ = self._maker_compartidos()
                texto = num_a_texto(gmf)
                if self.var_mk_gmf.get() != texto:
                    self.var_mk_gmf.set(texto)      # dispara el cálculo en vivo
                self.var_mk_cupo.set(f"Cupo exento de 4x1000 que le queda: {fmt_cop(cupo)} "
                                     f"({MARCA_COMPARTIDO})")
            except ValueError:
                self.var_mk_cupo.set("Revise el 4x1000, la UVT y el cupo en «Mi configuración».")
        else:
            self.var_mk_cupo.set("Sin datos de «Mi configuración»: se asume el cupo exento agotado "
                                 "(todo el débito paga 4x1000).")
        self._maker_en_vivo()

    def leer_maker(self) -> motor.ResultadoMaker:
        """Lee los campos y calcula. Lanza ``ValueError`` si algún dato no sirve."""
        if self.var_mk_enlazar.get():
            gmf, cupo, red = self._maker_compartidos()
        else:
            gmf, cupo, red = leer_numero(self.var_mk_gmf.get(), "4x1000"), 0.0, self._maker_red()
        return motor.calcular_maker(
            leer_numero(self.var_mk_capital.get(), "Capital inicial"),
            leer_numero(self.var_mk_venta.get(), "Tasa de venta"),
            leer_numero(self.var_mk_compra.get(), "Tasa de compra"),
            leer_numero(self.var_mk_comision.get(), "Comisión de la plataforma"),
            gmf, cupo, red)

    def calcular_maker(self) -> bool:
        """Botón «Calcular»: igual que el cálculo en vivo pero avisa si hay errores."""
        try:
            self.mk_resultado = self.leer_maker()
        except ValueError as e:
            self._error("No se pudo calcular", f"Revise estos datos:\n\n{e}")
            return False
        self._mostrar_maker(self.mk_resultado)
        return True

    def _maker_en_vivo(self):
        """Recalcula al escribir; con datos incompletos solo limpia, sin molestar con errores."""
        if not hasattr(self, "mk_celdas"):
            return  # aún se está construyendo la pestaña
        try:
            self.mk_resultado = self.leer_maker()
        except ValueError:
            self.mk_resultado = None
            self._limpiar_maker()
            return
        self._mostrar_maker(self.mk_resultado)

    def _limpiar_maker(self):
        for lab in self.mk_celdas.values():
            lab.configure(text="—", foreground=GRIS)
        for tj in self.tj_mk.values():
            tj.poner("—")
        self.var_mk_flujo.set("")
        self.var_mk_nota.set("Complete capital, tasa de venta y tasa de compra (mayores que 0) y revise el "
                             "4x1000 y el costo de red.")

    def _mostrar_maker(self, r: motor.ResultadoMaker):
        color = COLOR_VEREDICTO[r.veredicto]
        recibidos, pagados, gmf = r.montos_mostrados()
        textos = {
            2: f"{fmt_num(recibidos, 0)} COP",
            3: f"{fmt_num(gmf, 0)} COP",
            5: f"{fmt_num(r.usdt_recomprados, 2)} USDT",
            6: f"{fmt_num(r.comision, 2)} USDT",
            7: f"{fmt_num(r.capital_final, 2)} USDT",
            8: f"{'+' if r.ganancia_neta > 0 else ''}{fmt_num(r.ganancia_neta, 2)} USDT",
        }
        for c, txt in textos.items():
            self.mk_celdas[c].configure(text=txt, foreground=color if c == 8 else "#111827")
        self.tj_mk["ganancia"].poner(f"{'+' if r.ganancia_neta > 0 else ''}{fmt_num(r.ganancia_neta, 2)} USDT",
                                     TEXTO_VEREDICTO[r.veredicto], color)
        self.tj_mk["pct"].poner(fmt_pct(r.ganancia_pct, 2, True), "sobre el capital inicial", color)
        self.tj_mk["compra_max"].poner(f"$ {fmt_num(r.tasa_compra_max, 2)}",
                                       f"con venta a $ {fmt_num(r.tasa_venta, 2)}")
        self.tj_mk["venta_min"].poner(f"$ {fmt_num(r.tasa_venta_min, 2)}",
                                      f"con compra a $ {fmt_num(r.tasa_compra, 2)}")
        dif_cop = r.tasa_venta * r.margen_minimo_pct
        dif_sin_cupo = r.tasa_venta * r.margen_minimo_sin_cupo_pct
        self.tj_mk["dif_min"].poner(
            f"$ {fmt_num(dif_cop, 2)} ({fmt_pct(r.margen_minimo_pct, 2)})",
            f"para no perder, con el cupo que le queda · con el cupo agotado: $ {fmt_num(dif_sin_cupo, 2)} "
            f"({fmt_pct(r.margen_minimo_sin_cupo_pct, 2)})")
        self.var_mk_flujo.set(
            f"Recibir los {fmt_num(recibidos, 0)} COP de la venta no paga 4x1000. Al recomprar paga "
            f"{fmt_num(pagados, 0)} COP al vendedor + {fmt_num(gmf, 0)} COP de 4x1000 = {fmt_num(recibidos, 0)} "
            f"COP que salen de su cuenta (cupo exento consumido: {fmt_cop(r.cupo_consumido)}).")
        valor_cop = r.ganancia_neta * r.tasa_compra
        red = f" + costo de red {fmt_num(r.red_usdt, 2)} USDT" if r.red_usdt else " · sin costo de red"
        self.var_mk_nota.set(
            f"Equivale a unos {fmt_cop(valor_cop, signo=True)} al precio de recompra. "
            f"Comisión de la plataforma {fmt_num(r.comision_pct, 2)} % + 4x1000 {fmt_num(r.gmf_pct, 2)} % "
            f"sobre lo que exceda el cupo exento{red}.")
