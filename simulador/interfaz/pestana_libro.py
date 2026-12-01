"""Pestaña «9 · Reporte y Libro»: reporte P2P USDT/COP por rango, Libro Contable, enriquecimiento
(método de pago) y exportación CSV/XLSX/ZIP. Solo lee la base local; la red solo se usa al pulsar
«Enriquecer», en un hilo aparte que reporta por ``self._cola``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .. import credenciales as cr, libro as lb, movimientos as mv, reporte as rp
from .comun import ROJO, VERDE, Tarjeta, icono_ayuda
from .pestana_bot import leer_decimal
from .textos import AYUDAS_LIBRO

COLUMNAS_TABLA = (
    ("fecha_col", "Fecha", 128, "w"), ("tipo", "Tipo", 90, "w"), ("entrada_salida", "E/S", 60, "w"),
    ("par", "Par", 80, "w"), ("monto_bruto", "Bruto", 80, "e"), ("comision", "Comisión", 70, "e"),
    ("monto_neto", "Neto", 80, "e"), ("precio", "Precio", 80, "e"), ("cop_bruto", "COP", 95, "e"),
    ("contraparte_apodo", "Contraparte", 110, "w"), ("metodo_pago", "Método", 95, "w"),
    ("estado", "Estado", 85, "w"), ("enriquecido", "Enriq.", 55, "w"), ("uid", "UID", 110, "w"),
)


class LibroMixin:
    """Reporte resumido y Libro Contable USDT/COP."""

    def _tab_libro(self):
        tab = ttk.Frame(self.nb, padding=(14, 10))
        self.nb.add(tab, text="9 · Reporte y Libro")
        self.tab_libro = tab
        self.filas_libro_actuales: list[lb.FilaLibro] = []
        self.reporte_actual: rp.Reporte | None = None
        self._enriqueciendo = False
        self._cancelar_enr: threading.Event | None = None
        ttk.Label(tab, text="Reporte y Libro Contable P2P (USDT/COP)", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=1150, justify="left", text=(
            "Resume sus órdenes P2P completadas en un rango de fechas y arma el Libro de movimientos que ya "
            "sincronizó en «7 · Mi cuenta». No consulta internet salvo al pulsar «Enriquecer».")).pack(anchor="w")

        barra = ttk.Frame(tab)
        barra.pack(fill="x", pady=(8, 0))
        hoy = datetime.now(mv.ZONA_CO).date()
        self.var_lb_desde = tk.StringVar(value=hoy.replace(day=1).isoformat())
        self.var_lb_hasta = tk.StringVar(value=hoy.isoformat())
        self.var_lb_gmf_activo = tk.BooleanVar(value=False)
        self.var_lb_gmf = tk.StringVar(value="0,4")
        ttk.Label(barra, text="Desde").pack(side="left")
        ttk.Entry(barra, textvariable=self.var_lb_desde, width=11).pack(side="left", padx=4)
        ttk.Label(barra, text="Hasta").pack(side="left")
        ttk.Entry(barra, textvariable=self.var_lb_hasta, width=11).pack(side="left", padx=4)
        icono_ayuda(barra, AYUDAS_LIBRO["rango"]).pack(side="left", padx=(0, 8))
        for texto, dias in (("Este mes", None), ("30 días", 30), ("7 días", 7)):
            ttk.Button(barra, text=texto, style="Enlace.TButton",
                       command=lambda d=dias: self._rango_rapido(d)).pack(side="left")
        ttk.Checkbutton(barra, text="Restar 4x1000 (%)", variable=self.var_lb_gmf_activo).pack(side="left", padx=(12, 2))
        ttk.Entry(barra, textvariable=self.var_lb_gmf, width=5, justify="right").pack(side="left")
        icono_ayuda(barra, AYUDAS_LIBRO["gmf"]).pack(side="left", padx=4)
        ttk.Button(barra, text="Generar", style="Accion.TButton", command=self.generar_reporte).pack(side="left", padx=10)

        tarjetas = ttk.Frame(tab)
        tarjetas.pack(fill="x", pady=(8, 0))
        for c in range(5):
            tarjetas.columnconfigure(c, weight=1, uniform="rl")
        self.tj_lb = {}
        for i, (clave, titulo, ayuda) in enumerate((
                ("ordenes", "Órdenes (compras / ventas)", ""),
                ("usdt", "USDT comprado / vendido", "Bruto; el neto descuenta o suma la comisión."),
                ("cop", "COP pagado / recibido", ""),
                ("balance", "Balance en COP", AYUDAS_LIBRO["balance"]),
                ("tasas", "Tasa compra / venta", "Promedios ponderados: Σ COP ÷ Σ USDT."),
                ("spread", "Spread", "(tasa venta − tasa compra) ÷ tasa compra."),
                ("comision", "Comisiones (USDT)", "Las que traen sus órdenes (maker 0,25 % o taker 0,07 USDT)."),
                ("inventario", "USDT en inventario", "Neto comprado − neto vendido en el rango."),
                ("ganancia", "Ganancia realizada (USDT)", AYUDAS_LIBRO["ganancia"]),
                ("gmf", "4x1000 estimado (aparte)", AYUDAS_LIBRO["gmf"]))):
            tj = Tarjeta(tarjetas, titulo, ayuda)
            tj.grid(row=i // 5, column=i % 5, sticky="nsew", padx=(0 if i % 5 == 0 else 6, 0), pady=(0, 6))
            self.tj_lb[clave] = tj
        self.var_lb_formula = tk.StringVar(value="Fórmula de la ganancia: " + rp.FORMULA_GANANCIA)
        ttk.Label(tab, textvariable=self.var_lb_formula, style="Nota.TLabel", wraplength=1150,
                  justify="left").pack(fill="x")

        enr = ttk.Frame(tab)
        enr.pack(fill="x", pady=(6, 0))
        self.btn_enriquecer = ttk.Button(enr, text="Enriquecer (método de pago)", command=self.enriquecer_libro)
        self.btn_enriquecer.pack(side="left")
        self.btn_cancelar_enr = ttk.Button(enr, text="Cancelar", command=self.cancelar_enriquecimiento)
        self.btn_cancelar_enr.pack(side="left", padx=6)
        self.btn_cancelar_enr.state(["disabled"])
        icono_ayuda(enr, AYUDAS_LIBRO["enriquecer"]).pack(side="left")
        self.var_prog_enr = tk.DoubleVar(value=0.0)
        ttk.Progressbar(enr, variable=self.var_prog_enr, maximum=1.0, length=120).pack(side="left", padx=8)
        self.var_estado_enr = tk.StringVar()
        ttk.Label(enr, textvariable=self.var_estado_enr, style="Nota.TLabel", wraplength=520,
                  justify="left").pack(side="left", fill="x", expand=True)
        for texto, fn in (("Exportar ZIP", self.exportar_libro_zip), ("Exportar XLSX", self.exportar_libro_xlsx),
                          ("Exportar CSV", self.exportar_libro_csv)):
            ttk.Button(enr, text=texto, command=fn).pack(side="right", padx=(4, 0))
        icono_ayuda(enr, AYUDAS_LIBRO["exportar"]).pack(side="right", padx=4)

        self.var_lb_nota = tk.StringVar()
        ttk.Label(tab, textvariable=self.var_lb_nota, style="Nota.TLabel", wraplength=1150,
                  justify="left").pack(side="bottom", fill="x", pady=(4, 0))
        marco = ttk.Frame(tab)
        marco.pack(fill="both", expand=True, pady=(6, 0))
        cols = [c for c, *_ in COLUMNAS_TABLA]
        self.tree_libro = ttk.Treeview(marco, columns=cols, show="headings", height=6)
        for c, t, w, a in COLUMNAS_TABLA:
            self.tree_libro.heading(c, text=t)
            self.tree_libro.column(c, width=w, anchor=a, stretch=c in ("contraparte_apodo", "uid"))
        self.tree_libro.tag_configure("entrada", foreground=VERDE)
        self.tree_libro.tag_configure("salida", foreground=ROJO)
        self.tree_libro.tag_configure("no_suma", foreground="#9ca3af")
        barra_v = ttk.Scrollbar(marco, orient="vertical", command=self.tree_libro.yview)
        self.tree_libro.configure(yscrollcommand=barra_v.set)
        self.tree_libro.pack(side="left", fill="both", expand=True)
        barra_v.pack(side="right", fill="y")
        self.generar_reporte(silencioso=True)

    # ------------------------------------------------------------- reporte y libro
    def _rango_rapido(self, dias: int | None):
        hoy = datetime.now(mv.ZONA_CO).date()
        desde = hoy.replace(day=1) if dias is None else hoy - timedelta(days=dias - 1)
        self.var_lb_desde.set(desde.isoformat())
        self.var_lb_hasta.set(hoy.isoformat())
        self.generar_reporte()

    def _leer_rango(self) -> tuple[str, str, int, int]:
        desde, hasta = self.var_lb_desde.get().strip(), self.var_lb_hasta.get().strip()
        desde_ms, hasta_ms = mv.fecha_a_ms(desde), mv.fecha_a_ms(hasta, fin_del_dia=True)
        if desde_ms > hasta_ms:
            raise ValueError("La fecha «Desde» es posterior a «Hasta».")
        return desde, hasta, desde_ms, hasta_ms

    def generar_reporte(self, silencioso: bool = False) -> rp.Reporte | None:
        try:
            desde, hasta, desde_ms, hasta_ms = self._leer_rango()
            gmf = leer_decimal(self.var_lb_gmf.get(), "4x1000") if self.var_lb_gmf_activo.get() else None
        except ValueError as e:
            if not silencioso:
                self._error("Rango no válido", str(e))
            return None
        try:
            r = rp.generar(self.base_mov, desde_ms, hasta_ms, gmf)
            filas = lb.filas_libro(self.base_mov, desde_ms, hasta_ms)
            claves = self.base_mov.claves_historial_p2p()
        except Exception as e:  # base dañada o bloqueada: la app sigue usable
            self.var_lb_nota.set(cr.sanitizar(f"No se pudo leer la base local ({e.__class__.__name__})."))
            return None
        self.reporte_actual, self.filas_libro_actuales = r, filas
        self._mostrar_reporte(r)
        self.tree_libro.delete(*self.tree_libro.get_children())
        for f in filas:
            etiqueta = ("entrada" if f.direccion == mv.ENTRADA else "salida" if f.direccion == mv.SALIDA
                        else "no_suma") if f.cuenta_en_totales else "no_suma"
            valores = []
            for c, *_ in COLUMNAS_TABLA:
                v = getattr(f, c)
                valores.append(mv.fmt_monto(v) if isinstance(v, Decimal) else (v or ""))
            self.tree_libro.insert("", "end", iid=f.uid, tags=(etiqueta,), values=valores)
        campos = (f" Campos del historial P2P vistos al sincronizar: {', '.join(claves)}." if claves else "")
        self.var_lb_nota.set(f"{len(filas)} movimiento(s) en el Libro ({desde} a {hasta}, hora de Colombia); "
                             f"el reporte usa solo P2P USDT/COP completadas.{campos} " + " ".join(r.avisos))
        return r

    def _mostrar_reporte(self, r: rp.Reporte):
        f = rp.fmt
        self.tj_lb["ordenes"].poner(f"{r.n_ordenes}", f"{r.n_compras} compras / {r.n_ventas} ventas")
        self.tj_lb["usdt"].poner(f"{f(r.usdt_comprado)} / {f(r.usdt_vendido)}",
                                 f"Neto {f(r.usdt_neto_comprado)} / {f(r.usdt_neto_vendido)}")
        self.tj_lb["cop"].poner(f"$ {f(r.cop_pagado, 0)}", f"Recibido $ {f(r.cop_recibido, 0)}")
        self.tj_lb["balance"].poner(f"$ {f(r.balance_cop, 0)}", "Flujo de caja, no ganancia",
                                    color=VERDE if r.balance_cop > 0 else ROJO if r.balance_cop < 0 else "#111827")
        self.tj_lb["tasas"].poner(f"{f(r.tasa_compra)} / {f(r.tasa_venta)}", "COP por USDT")
        self.tj_lb["spread"].poner("—" if r.spread_pct is None else f"{f(r.spread_pct * 100)} %", "")
        self.tj_lb["comision"].poner(f(r.comision_total, 4), f"Compras {f(r.comision_compras, 4)} · "
                                                             f"ventas {f(r.comision_ventas, 4)}")
        self.tj_lb["inventario"].poner(f(r.inventario_usdt, 4), "USDT netos que quedaron sin vender")
        g = r.ganancia_usdt
        self.tj_lb["ganancia"].poner("—" if g is None else f"{f(g, 4)} USDT",
                                     "Necesita compras y ventas en el rango" if g is None else
                                     f"sobre v = {f(r.volumen_realizado, 4)} USDT",
                                     color=VERDE if g and g > 0 else ROJO if g and g < 0 else "#111827")
        self.tj_lb["gmf"].poner("—" if r.gmf_cop is None else f"$ {f(r.gmf_cop, 0)}",
                                "Active «Restar 4x1000»" if r.gmf_cop is None else "Dato bancario, aparte")

    # ------------------------------------------------------------- enriquecimiento
    def enriquecer_libro(self, **kw):
        if self._enriqueciendo:
            return
        self._enriqueciendo = True
        self._cancelar_enr = cancelar = threading.Event()
        self.btn_enriquecer.state(["disabled"])
        self.btn_cancelar_enr.state(["!disabled"])
        self.var_prog_enr.set(0.0)
        self.var_estado_enr.set("Probando el detalle de orden con una sola orden...")
        base, cola = self.base_mov, self._cola

        def progreso(texto, fraccion):
            cola.put(("libro_progreso", (texto, fraccion)))

        def trabajo():
            try:
                res = lb.enriquecer_configuracion(base, progreso=progreso, cancelar=cancelar, **kw)
            except Exception as e:
                res = lb.ResultadoEnriquecimiento("ERROR", cr.sanitizar(f"Error inesperado ({e.__class__.__name__})."))
            cola.put(("libro_fin", res))

        threading.Thread(target=trabajo, daemon=True).start()

    def cancelar_enriquecimiento(self):
        if self._cancelar_enr is not None:
            self._cancelar_enr.set()
            self.var_estado_enr.set("Cancelando... (se conserva lo hecho; puede reanudar después)")

    def _progreso_libro(self, datos):
        texto, fraccion = datos
        self.var_prog_enr.set(fraccion)
        self.var_estado_enr.set(texto)

    def _fin_enriquecimiento(self, res: lb.ResultadoEnriquecimiento):
        self._enriqueciendo = False
        self.btn_enriquecer.state(["!disabled"])
        self.btn_cancelar_enr.state(["disabled"])
        self.var_prog_enr.set(1.0 if res.estado == "OK" else 0.0)
        self.ultimo_enriquecimiento = res
        self.var_estado_enr.set(cr.sanitizar(res.mensaje))
        self.generar_reporte(silencioso=True)

    # ------------------------------------------------------------- exportación
    def _exportar_libro(self, ruta, extension, nombre, funcion):
        if not self.filas_libro_actuales:
            if self.smoke:
                raise RuntimeError("No hay movimientos en el Libro para exportar.")
            self._error("Exportar", "No hay movimientos en el rango elegido.")
            return None
        desde, hasta = self.var_lb_desde.get().strip(), self.var_lb_hasta.get().strip()
        if not ruta:
            carpeta = lb.carpeta_exportes()
            try:
                carpeta.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            ruta = filedialog.asksaveasfilename(
                parent=self, title="Exportar Libro", defaultextension=extension, initialdir=str(carpeta),
                initialfile=lb.nombre_archivo(desde, hasta, extension), filetypes=[(nombre, f"*{extension}")])
        if not ruta:
            return None
        try:
            funcion(ruta, desde, hasta)
        except OSError as e:
            self._error("No se pudo guardar", cr.sanitizar(str(e)))
            return None
        self._estado(f"Libro exportado ({len(self.filas_libro_actuales)} filas): {ruta}")
        return ruta

    def exportar_libro_csv(self, ruta: str | None = None):
        return self._exportar_libro(ruta, ".csv", "CSV (Excel)",
                                    lambda r, *_: lb.exportar_csv(r, self.filas_libro_actuales))

    def exportar_libro_xlsx(self, ruta: str | None = None):
        return self._exportar_libro(ruta, ".xlsx", "Libro de Excel",
                                    lambda r, *_: lb.exportar_xlsx(r, self.filas_libro_actuales))

    def exportar_libro_zip(self, ruta: str | None = None):
        return self._exportar_libro(ruta, ".zip", "Paquete ZIP",
                                    lambda r, d, h: lb.exportar_zip(r, self.filas_libro_actuales,
                                                                    self.reporte_actual, d, h))
