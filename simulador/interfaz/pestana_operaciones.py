"""Pestaña «3 · Mis operaciones»: las 10 operaciones compra -> venta editables."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from .. import motor
from ..motor import Operacion, fmt_cop, fmt_num, fmt_pct
from .comun import (AMBAR, BLANCO, COLOR_VEREDICTO, FONDO, FUENTE, GRIS, ROJO, TEXTO_VEREDICTO,
                    icono_ayuda, leer_numero, num_a_texto)

COLUMNAS = (
    ("#", "", 3),
    ("Compro a", "Precio al que compra cada USDT (COP). Formato 3.463 o 3463,5.", 11),
    ("Vendo a", "Precio al que vende cada USDT (COP).", 11),
    ("¿Cuánto?", "Monto de la operación, en pesos o en USDT.", 12),
    ("En", "Unidad del monto: COP (pesos) o USDT.", 6),
    ("Gano / pierdo", "Resultado en pesos después de TODOS los costos.", 13),
    ("%", "Resultado como porcentaje del dinero invertido.", 9),
    ("Vender mínimo a", "Punto de equilibrio: precio de venta mínimo para no perder.", 13),
    ("Margen", "Cuántos pesos por USDT quedó la venta por encima (+) o por debajo (−) del mínimo.", 9),
    ("Resultado", "Gana, pierde o queda igual.", 11),
)


class OperacionesMixin:
    """Tabla editable de operaciones y sus resultados en línea."""

    def _tab_operaciones(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="3 · Mis operaciones")
        self.tab_operaciones = tab
        ttk.Label(tab, text=f"Sus operaciones (hasta {self.N_OPERACIONES} al día)",
                  style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=1150, justify="left", text=(
            "Use solo las filas que necesite: las que deje vacías se ignoran (si hace 3 o 5 al día, llene 3 o 5). "
            "Cada fila es una operación: compra USDT a un precio y después los vende a otro. Escriba sus "
            "precios (o cópielos desde «Precios del mercado») y pulse «Calcular». Los costos se aplican según "
            "«Mi configuración» y las filas se procesan en orden para llevar la cuenta del 4x1000 del mes."
        )).pack(anchor="w")

        tabla = ttk.Frame(tab, style="Tarjeta.TFrame", padding=(10, 8))
        tabla.pack(anchor="w", pady=10)
        for c, (titulo, ayuda, ancho) in enumerate(COLUMNAS):
            cab = tk.Frame(tabla, background=BLANCO)
            cab.grid(row=0, column=c, padx=4, pady=(0, 6), sticky="e" if 0 < c < 4 or 4 < c < 9 else "w")
            tk.Label(cab, text=titulo, font=(FUENTE, 9, "bold"), background=BLANCO).pack(side="left")
            if ayuda:
                icono_ayuda(cab, ayuda).pack(side="left", padx=(3, 0))
            if c == 5:  # separador visual entre datos y resultados
                tk.Frame(tabla, background="#d1d5db", width=2).grid(row=0, column=c, rowspan=self.N_OPERACIONES + 1,
                                                                   sticky="nsw", padx=(0, 0))
        self.filas_op = []
        for i in range(self.N_OPERACIONES):
            fila = SimpleNamespace(compra=tk.StringVar(), venta=tk.StringVar(),
                                   monto=tk.StringVar(), unidad=tk.StringVar(value="COP"))
            tk.Label(tabla, text=str(i + 1), background=BLANCO, foreground=GRIS).grid(row=i + 1, column=0, padx=4)
            for c, var in enumerate((fila.compra, fila.venta, fila.monto), start=1):
                ttk.Entry(tabla, textvariable=var, width=COLUMNAS[c][2], justify="right").grid(
                    row=i + 1, column=c, padx=4, pady=2)
            ttk.Combobox(tabla, textvariable=fila.unidad, values=("COP", "USDT"), state="readonly",
                         width=6).grid(row=i + 1, column=4, padx=4)
            fila.etiquetas = []
            for c in range(5, 10):
                lab = tk.Label(tabla, text="", anchor="e" if c < 9 else "w", width=COLUMNAS[c][2],
                               background=BLANCO, font=(FUENTE, 10, "bold" if c in (5, 9) else "normal"))
                lab.grid(row=i + 1, column=c, padx=(10 if c == 5 else 4, 4))
                fila.etiquetas.append(lab)
            self.filas_op.append(fila)

        bot = ttk.Frame(tab)
        bot.pack(fill="x")
        ttk.Button(bot, text="▶ Calcular (F5)", style="Accion.TButton", command=self.analizar).pack(side="left")
        ttk.Button(bot, text="Cargar ejemplo", command=self.cargar_ejemplo).pack(side="left", padx=8)
        ttk.Button(bot, text="Borrar resultados", command=self._limpiar_resultados_ops).pack(side="left")
        ttk.Checkbutton(bot, variable=self.vars_param["usa_red_usdt"],
                        text="Mover USDT por blockchain (costo de red)").pack(side="left", padx=(16, 4))
        self.var_red_ops = tk.StringVar()
        ttk.Label(bot, textvariable=self.var_red_ops, style="Nota.TLabel").pack(side="left")
        self.var_total_ops = tk.StringVar()
        ttk.Label(bot, textvariable=self.var_total_ops, style="Seccion.TLabel").pack(side="right")

        self.var_origen_precios = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.var_origen_precios, style="Adv.TLabel", wraplength=1150,
                  justify="left").pack(fill="x", pady=(8, 0))
        self.var_aviso_cupo = tk.StringVar(value="")
        tk.Label(tab, textvariable=self.var_aviso_cupo, foreground=ROJO, background=FONDO, wraplength=1150,
                 justify="left", font=(FUENTE, 9, "bold")).pack(fill="x")
        self.var_aviso_tope = tk.StringVar(value="")
        tk.Label(tab, textvariable=self.var_aviso_tope, foreground=AMBAR, background=FONDO, wraplength=1150,
                 justify="left", font=(FUENTE, 9, "bold")).pack(fill="x")
        ttk.Label(tab, style="Nota.TLabel", wraplength=1150, justify="left", text=(
            "El ejemplo usa precios reales de nov-2026 (3.450 a 3.650 COP): rebotes que ganan, compras en un "
            "pico que pierden, una compra y venta inmediata (pierde), operaciones que agotan el cupo exento "
            "de 4x1000 y la #10, que queda casi igual (sin costo de red).")).pack(fill="x", pady=(6, 0))
        self._actualizar_red_ops()
        self.cargar_ejemplo()

    def _actualizar_red_ops(self):
        """Etiqueta junto a «Calcular»: si se cobra o no el costo de red."""
        if not self.vars_param["usa_red_usdt"].get():
            self.var_red_ops.set("Red USDT: no se cobra (operación interna)")
            return
        try:
            red = leer_numero(self.vars_param["fijo_red_usdt"].get(), "Costo de red")
            self.var_red_ops.set(f"Red USDT: {fmt_num(red, 2).rstrip('0').rstrip(',')} USDT por operación")
        except ValueError:
            self.var_red_ops.set("Red USDT: revise el costo de red en «Mi configuración»")

    def cargar_ejemplo(self):
        """Carga las 10 operaciones de ejemplo de ``motor.operaciones_ejemplo``."""
        for fila, op in zip(self.filas_op, motor.operaciones_ejemplo()):
            fila.compra.set(num_a_texto(op.precio_compra))
            fila.venta.set(num_a_texto(op.precio_venta))
            fila.monto.set(num_a_texto(op.monto))
            fila.unidad.set(op.unidad)
        self.var_origen_precios.set("")
        self._limpiar_resultados_ops()

    def _limpiar_resultados_ops(self):
        for fila in self.filas_op:
            for lab in fila.etiquetas:
                lab.configure(text="")
        self.var_total_ops.set("")
        self.var_aviso_tope.set("")
        self.var_aviso_cupo.set("")

    def leer_operaciones(self) -> list[Operacion]:
        """Lee las filas con datos (las completamente vacías se omiten).

        Lanza ``ValueError`` indicando la fila con problemas, o si no hay ninguna operación.
        """
        ops, errores = [], []
        self.filas_usadas = []
        for i, fila in enumerate(self.filas_op, start=1):
            if not (fila.compra.get().strip() or fila.venta.get().strip() or fila.monto.get().strip()):
                continue
            try:
                op = Operacion(leer_numero(fila.compra.get(), f"Fila {i}, «Compro a»"),
                               leer_numero(fila.venta.get(), f"Fila {i}, «Vendo a»"),
                               leer_numero(fila.monto.get(), f"Fila {i}, «¿Cuánto?»"),
                               fila.unidad.get() or "COP")
                if min(op.precio_compra, op.precio_venta, op.monto) <= 0:
                    raise ValueError(f"Fila {i}: precios y monto deben ser mayores que 0.")
                ops.append(op)
                self.filas_usadas.append(fila)
            except ValueError as e:
                errores.append(str(e))
        if errores:
            raise ValueError("\n".join(errores))
        if not ops:
            raise ValueError("Escriba al menos una operación (precio de compra, de venta y monto).")
        return ops

    def _mostrar_en_operaciones(self):
        usadas = {id(f) for f in self.filas_usadas}
        for fila in self.filas_op:  # las filas vacías no deben conservar resultados viejos
            if id(fila) not in usadas:
                for lab in fila.etiquetas:
                    lab.configure(text="")
        for fila, r in zip(self.filas_usadas, self.resultados):
            color = COLOR_VEREDICTO[r.veredicto]
            textos = (fmt_cop(r.neto_cop, signo=True), fmt_pct(r.neto_pct, 2, True), fmt_num(r.ps_min, 2),
                      f"{'+' if r.margen_equilibrio > 0 else ''}{fmt_num(r.margen_equilibrio, 2)}",
                      TEXTO_VEREDICTO[r.veredicto])
            for lab, txt in zip(fila.etiquetas, textos):
                lab.configure(text=txt, fg=color)
        res = self.resumen
        self.var_total_ops.set(f"Total: {fmt_cop(res.neto_total, signo=True)} "
                               f"({fmt_pct(res.neto_pct_total, 3, True)})")
        self.var_aviso_tope.set(motor.aviso_tope_movimientos(res))
        self.var_aviso_cupo.set(motor.aviso_cupo_gmf(res, self.params_usados))
