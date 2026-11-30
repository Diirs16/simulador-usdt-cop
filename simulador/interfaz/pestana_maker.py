"""Pestaña «6 · Maker»: vender USDT por COP y recomprarlos más barato (con 4x1000)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import motor
from ..motor import fmt_cop, fmt_num, fmt_pct
from .comun import (BLANCO, COLOR_VEREDICTO, FUENTE, GRIS, TEXTO_VEREDICTO, Tarjeta, icono_ayuda,
                    leer_numero)

#: Columnas de la tabla: (título, ayuda, tipo). Tipo «e» = campo editable, «r» = resultado.
COLUMNAS_MAKER = (
    ("Capital inicial\n(USDT)", "USDT que pone a la venta como maker.", "e"),
    ("Tasa venta\n(COP/USDT)", "Pesos por USDT a los que vende (su anuncio en «Comprar»).", "e"),
    ("COP\nrecibidos", "Capital inicial × tasa de venta.", "r"),
    ("4x1000\n(COP)", "0,4 % sobre los pesos que paga al recomprar (débito de su cuenta). "
                     "Se toma de «Mi configuración» si pulsa el botón de abajo.", "r"),
    ("Tasa compra\n(COP/USDT)", "Pesos por USDT a los que recompra (su anuncio en «Vender»). "
                                "Menor que la de venta para ganar.", "e"),
    ("USDT\nrecomprados", "COP recibidos ÷ tasa de compra.", "r"),
    ("Comisión\nplataforma", "USDT recomprados × cobro de la plataforma (0,4 % por defecto).", "r"),
    ("Capital\nfinal (USDT)", "USDT recomprados − comisión.", "r"),
    ("Ganancia\nneta (USDT)", "Capital final − capital inicial.", "r"),
)


class MakerMixin:
    """Calculadora maker en pesos: capital → COP → USDT recomprados, con plataforma y 4x1000."""

    def _tab_maker(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="6 · Maker (COP)")
        self.tab_maker = tab
        ttk.Label(tab, text="Calculadora como maker", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=1150, justify="left", text=(
            "Vende USDT a una tasa en pesos, recibe COP y los usa para recomprar USDT a una tasa menor. "
            "Lo que sobra es su ganancia en USDT, ya descontados el cobro de la plataforma y el 4x1000. Es independiente de las 10 "
            "operaciones de «Mis operaciones»: allí compra primero; aquí vende primero.")).pack(anchor="w")

        self.var_mk_capital = tk.StringVar(value="200")
        self.var_mk_venta = tk.StringVar(value="3.520")
        self.var_mk_compra = tk.StringVar(value="3.480")
        self.var_mk_comision = tk.StringVar(value="0,4")
        self.var_mk_gmf = tk.StringVar(value="0,4")
        self.mk_resultado: motor.ResultadoMaker | None = None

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
        ttk.Label(opciones, text="Plataforma (%)").pack(side="left", padx=(16, 4))
        ttk.Entry(opciones, textvariable=self.var_mk_comision, width=7, justify="right").pack(side="left")
        icono_ayuda(opciones, "Cobro de la plataforma (Binance): 0,4 % sobre los USDT recomprados, como en "
                              "la tabla de referencia. Cámbielo si su nivel tiene descuento.").pack(
            side="left", padx=(4, 0))
        ttk.Label(opciones, text="4x1000 (%)").pack(side="left", padx=(16, 4))
        ttk.Entry(opciones, textvariable=self.var_mk_gmf, width=7, justify="right").pack(side="left")
        icono_ayuda(opciones, "Impuesto 4x1000 (0,4 %) sobre los pesos que paga al recomprar los USDT. "
                              "Es plano: no descuenta el cupo exento mensual. Ponga 0 si su cuenta "
                              "está exenta.").pack(side="left", padx=(4, 0))
        ttk.Button(opciones, text="Usar el 4x1000 de «Mi configuración»",
                   command=self._maker_usar_gmf).pack(side="left", padx=12)

        tarjetas = ttk.Frame(tab)
        tarjetas.pack(fill="x", pady=(14, 0))
        for c in range(4):
            tarjetas.columnconfigure(c, weight=1, uniform="mkt")
        self.tj_mk = {
            "ganancia": Tarjeta(tarjetas, "Ganancia neta", "Capital final − capital inicial, en USDT."),
            "pct": Tarjeta(tarjetas, "Retorno", "Ganancia neta ÷ capital inicial."),
            "compra_max": Tarjeta(tarjetas, "Recomprar a máximo", "Tasa de compra más alta con la que "
                                  "todavía no pierde (equilibrio)."),
            "venta_min": Tarjeta(tarjetas, "Vender a mínimo", "Tasa de venta más baja con la que todavía "
                                 "no pierde, con su tasa de compra."),
        }
        for c, tj in enumerate(self.tj_mk.values()):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0))

        self.var_mk_nota = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.var_mk_nota, style="Adv.TLabel", wraplength=1150,
                  justify="left").pack(fill="x", pady=(10, 0))
        ttk.Label(tab, style="Nota.TLabel", wraplength=1150, justify="left", text=(
            "Educativo, no es asesoría financiera. No incluye comisiones del exchange, red ni slippage; "
            "use «Mi configuración» y «Mis operaciones» para el análisis completo de compra → venta.")).pack(
            fill="x", pady=(6, 0))

        for var in (self.var_mk_capital, self.var_mk_venta, self.var_mk_compra, self.var_mk_comision,
                    self.var_mk_gmf):
            var.trace_add("write", lambda *_a: self._maker_en_vivo())
        self._maker_en_vivo()

    # ------------------------------------------------------------------ lógica
    def _maker_usar_gmf(self):
        """Copia la tasa del 4x1000 de «Mi configuración» al 4x1000 del maker."""
        self.var_mk_gmf.set(str(self.vars_param["gmf_tasa_pct"].get()))

    def leer_maker(self) -> motor.ResultadoMaker:
        """Lee los campos y calcula. Lanza ``ValueError`` si algún dato no sirve."""
        return motor.calcular_maker(
            leer_numero(self.var_mk_capital.get(), "Capital inicial"),
            leer_numero(self.var_mk_venta.get(), "Tasa de venta"),
            leer_numero(self.var_mk_compra.get(), "Tasa de compra"),
            leer_numero(self.var_mk_comision.get(), "Plataforma"),
            leer_numero(self.var_mk_gmf.get(), "4x1000"))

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
        self.var_mk_nota.set("Complete capital, tasa de venta y tasa de compra (mayores que 0).")

    def _mostrar_maker(self, r: motor.ResultadoMaker):
        color = COLOR_VEREDICTO[r.veredicto]
        textos = {
            2: f"{fmt_num(r.cop_recibidos, 0)} COP",
            3: f"{fmt_num(r.gmf_cop, 0)} COP",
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
        valor_cop = r.ganancia_neta * r.tasa_compra
        self.var_mk_nota.set(
            f"Equivale a unos {fmt_cop(valor_cop, signo=True)} al precio de recompra. "
            f"Plataforma {fmt_num(r.comision_pct, 2)} % + 4x1000 {fmt_num(r.gmf_pct, 2)} %.")
