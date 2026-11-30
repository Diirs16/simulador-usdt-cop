"""Pestaña «7 · Mi cuenta y movimientos»: saldos y movimientos reales de Binance (solo lectura).

Al abrir la app solo se lee la base local (``%LOCALAPPDATA%/SimuladorUSDT/datos``); la red se usa
únicamente al pulsar «Sincronizar movimientos», en un hilo aparte que reporta por ``self._cola``.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .. import credenciales as cr, movimientos as mv
from .comun import GRIS, ROJO, VERDE, Tarjeta, icono_ayuda
from .textos import AYUDAS_CUENTA

TODOS = "Todos"
TODAS = "Todas"
OPCIONES_DIRECCION = {TODOS: None, "Entradas": mv.ENTRADA, "Salidas": mv.SALIDA, "Internos": mv.INTERNO}

#: (id, título, ancho, alineación)
COLUMNAS_TABLA = (
    ("fecha", "Fecha (Colombia)", 128, "w"),
    ("direccion", "Dirección", 64, "w"),
    ("tipo", "Tipo", 132, "w"),
    ("activo", "Activo / Par", 112, "w"),
    ("bruto", "Monto bruto", 95, "e"),
    ("comision", "Comisión", 100, "e"),
    ("neto", "Monto neto", 95, "e"),
    ("estado", "Estado", 95, "w"),
    ("id", "ID", 100, "w"),
)


def _resumen_monedas(montos: dict, principal: str | None) -> tuple[str, str]:
    """(valor grande, detalle) sin sumar monedas distintas."""
    if not montos:
        return "0", "Sin movimientos que sumen."
    orden = sorted(montos, key=lambda a: (a != (principal or "USDT"), a))
    primero = orden[0]
    detalle = " · ".join(f"{mv.fmt_monto(montos[a])} {a}" for a in orden[1:])
    return f"{mv.fmt_monto(montos[primero])} {primero}", (f"También: {detalle}" if detalle else "")


class CuentaMixin:
    """Saldos, sincronización, filtros, tabla, totales y exportación de movimientos."""

    def _tab_cuenta(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="7 · Mi cuenta y movimientos")
        self.tab_cuenta = tab
        self.base_mov = mv.BaseMovimientos()
        self._sincronizando = False
        self._cancelar_sync: threading.Event | None = None
        self.movs_filtrados: list[mv.Movimiento] = []
        self._nota_base = ""

        ttk.Label(tab, text="Mi cuenta de Binance y movimientos", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=940, justify="left", text=(
            "Consulta con su clave de SOLO LECTURA los saldos y todos los movimientos (depósitos, retiros, "
            "P2P, Spot, Convert, Pay y transferencias) y los guarda en su equipo, con sus comisiones. "
            "Nada se descarga hasta que pulse «Sincronizar movimientos».")).pack(anchor="w")

        # --- barra de sincronización
        barra = ttk.Frame(tab)
        barra.pack(fill="x", pady=(8, 0))
        self.btn_sync = ttk.Button(barra, text="Sincronizar movimientos", style="Accion.TButton",
                                   command=self.sincronizar_movimientos)
        self.btn_sync.pack(side="left")
        self.btn_cancelar_sync = ttk.Button(barra, text="Cancelar", command=self.cancelar_sincronizacion)
        self.btn_cancelar_sync.pack(side="left", padx=6)
        self.btn_cancelar_sync.state(["disabled"])
        icono_ayuda(barra, AYUDAS_CUENTA["sincronizar"]).pack(side="left", padx=(0, 8))
        self.var_prog_cuenta = tk.DoubleVar(value=0.0)
        ttk.Progressbar(barra, variable=self.var_prog_cuenta, maximum=1.0, length=140).pack(side="left")
        self.var_estado_cuenta = tk.StringVar()
        ttk.Label(barra, textvariable=self.var_estado_cuenta, style="Nota.TLabel", wraplength=480,
                  justify="left").pack(side="left", padx=10, fill="x", expand=True)

        # --- saldos
        saldos = ttk.Frame(tab)
        saldos.pack(fill="x", pady=(8, 0))
        for c in range(4):
            saldos.columnconfigure(c, weight=1, uniform="sc")
        self.tj_saldo_spot = Tarjeta(saldos, "USDT en Spot", AYUDAS_CUENTA["spot"])
        self.tj_saldo_fondos = Tarjeta(saldos, "USDT en Fondos (P2P)", AYUDAS_CUENTA["fondos"])
        self.tj_saldo_total = Tarjeta(saldos, "USDT total", AYUDAS_CUENTA["total"])
        self.tj_saldo_otros = Tarjeta(saldos, "Otros activos", AYUDAS_CUENTA["otros"])
        for c, tj in enumerate((self.tj_saldo_spot, self.tj_saldo_fondos, self.tj_saldo_total,
                                self.tj_saldo_otros)):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 6, 0))

        # --- filtros
        filtros = ttk.LabelFrame(tab, text="Filtros", padding=(10, 6))
        filtros.pack(fill="x", pady=(8, 0))
        self.var_f_dir = tk.StringVar(value=TODOS)
        self.var_f_tipo = tk.StringVar(value=TODOS)
        self.var_f_activo = tk.StringVar(value=TODAS)
        self.var_f_desde = tk.StringVar()
        self.var_f_hasta = tk.StringVar()
        ttk.Label(filtros, text="Dirección").grid(row=0, column=0, padx=(0, 4))
        self.cb_f_dir = ttk.Combobox(filtros, textvariable=self.var_f_dir, state="readonly", width=10,
                                     values=list(OPCIONES_DIRECCION))
        self.cb_f_dir.grid(row=0, column=1)
        ttk.Label(filtros, text="Tipo").grid(row=0, column=2, padx=(8, 4))
        self.cb_f_tipo = ttk.Combobox(filtros, textvariable=self.var_f_tipo, state="readonly", width=15,
                                      values=[TODOS])
        self.cb_f_tipo.grid(row=0, column=3)
        ttk.Label(filtros, text="Moneda").grid(row=0, column=4, padx=(8, 4))
        self.cb_f_activo = ttk.Combobox(filtros, textvariable=self.var_f_activo, state="readonly", width=9,
                                        values=[TODAS])
        self.cb_f_activo.grid(row=0, column=5)
        ttk.Label(filtros, text="Desde").grid(row=0, column=6, padx=(8, 4))
        ttk.Entry(filtros, textvariable=self.var_f_desde, width=10).grid(row=0, column=7)
        ttk.Label(filtros, text="Hasta").grid(row=0, column=8, padx=(8, 4))
        ttk.Entry(filtros, textvariable=self.var_f_hasta, width=10).grid(row=0, column=9)
        icono_ayuda(filtros, AYUDAS_CUENTA["fechas"]).grid(row=0, column=10, padx=4)
        ttk.Button(filtros, text="Aplicar", width=8, command=self.aplicar_filtros_cuenta).grid(row=0, column=11, padx=(8, 0))
        ttk.Button(filtros, text="Limpiar", width=8, command=self.limpiar_filtros_cuenta).grid(row=0, column=12, padx=4)
        for cb in (self.cb_f_dir, self.cb_f_tipo, self.cb_f_activo):
            cb.bind("<<ComboboxSelected>>", lambda _e: self.aplicar_filtros_cuenta())

        # --- totales y exportación
        self.var_nota_cuenta = tk.StringVar()
        ttk.Label(tab, textvariable=self.var_nota_cuenta, style="Nota.TLabel", wraplength=940,
                  justify="left").pack(side="bottom", fill="x", pady=(6, 0))
        pie = ttk.Frame(tab)
        pie.pack(side="bottom", fill="x", pady=(8, 0))
        for c in range(3):
            pie.columnconfigure(c, weight=1, uniform="tt")
        self.tj_tot_entradas = Tarjeta(pie, "Total entradas (neto)", AYUDAS_CUENTA["entradas"])
        self.tj_tot_salidas = Tarjeta(pie, "Total salidas (neto)", AYUDAS_CUENTA["salidas"])
        self.tj_tot_comisiones = Tarjeta(pie, "Total comisiones pagadas", AYUDAS_CUENTA["comisiones"])
        for c, tj in enumerate((self.tj_tot_entradas, self.tj_tot_salidas, self.tj_tot_comisiones)):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 6, 0))
        acciones = ttk.Frame(pie)
        acciones.grid(row=0, column=3, sticky="ns", padx=(10, 0))
        ttk.Button(acciones, text="Exportar CSV", command=self.exportar_movimientos_csv).pack(fill="x")
        ttk.Button(acciones, text="Exportar XLSX", command=self.exportar_movimientos_xlsx).pack(fill="x", pady=4)

        # --- tabla (al final: es lo que se encoge si la ventana es baja)
        marco = ttk.Frame(tab)
        marco.pack(fill="both", expand=True, pady=(8, 0))
        cols = [c for c, *_ in COLUMNAS_TABLA]
        self.tree_mov = ttk.Treeview(marco, columns=cols, show="headings", height=6, selectmode="browse")
        for c, titulo, ancho, al in COLUMNAS_TABLA:
            self.tree_mov.heading(c, text=titulo)
            self.tree_mov.column(c, width=ancho, anchor=al, stretch=c in ("activo", "id"))
        self.tree_mov.tag_configure("entrada", foreground=VERDE)
        self.tree_mov.tag_configure("salida", foreground=ROJO)
        self.tree_mov.tag_configure("interno", foreground=GRIS)
        self.tree_mov.tag_configure("no_suma", foreground="#9ca3af")
        barra_v = ttk.Scrollbar(marco, orient="vertical", command=self.tree_mov.yview)
        self.tree_mov.configure(yscrollcommand=barra_v.set)
        self.tree_mov.pack(side="left", fill="both", expand=True)
        barra_v.pack(side="right", fill="y")

        self.recargar_cuenta()

    # ------------------------------------------------------------- lectura local
    def recargar_cuenta(self):
        """Lee saldos, opciones de filtro y movimientos desde la base local (sin red)."""
        try:
            cats, activos = self.base_mov.opciones()
            saldos, fecha = self.base_mov.leer_saldos()
        except Exception as e:  # base dañada o bloqueada: la app sigue usable
            self.var_estado_cuenta.set(cr.sanitizar(f"No se pudo leer la base local ({e.__class__.__name__})."))
            cats, activos, saldos, fecha = [], [], [], None
        self.cb_f_tipo.configure(values=[TODOS, *cats])
        self.cb_f_activo.configure(values=[TODAS, *activos])
        if self.var_f_tipo.get() not in (TODOS, *cats):
            self.var_f_tipo.set(TODOS)
        if self.var_f_activo.get() not in (TODAS, *activos):
            self.var_f_activo.set(TODAS)
        self._mostrar_saldos(saldos, fecha)
        if not self._sincronizando and not self.var_estado_cuenta.get():
            ultima = self.base_mov.ultima_sincronizacion() if self.base_mov.existe() else None
            self.var_estado_cuenta.set(
                f"Última sincronización: {mv.ms_a_texto(ultima)}." if ultima else
                "Sin sincronizar todavía. Requiere la clave de solo lectura guardada (ver Ayuda).")
        self._nota_base = (
            f"Datos guardados solo en este equipo: {self.base_mov.ruta}. Hora de Colombia. Las "
            "transferencias entre Spot y Fondos, los cancelados y los pendientes no suman a los totales.")
        self.aplicar_filtros_cuenta(silencioso=True)

    def _mostrar_saldos(self, saldos: list[mv.Saldo], fecha_ms: int | None):
        def usdt(billetera):
            return next((s for s in saldos if s.billetera == billetera and s.activo == "USDT"), None)
        cuando = f"Consultado {mv.ms_a_texto(fecha_ms)}" if fecha_ms else "Sin consultar"
        for tj, s in ((self.tj_saldo_spot, usdt("SPOT")), (self.tj_saldo_fondos, usdt("FONDOS"))):
            if s is None:
                tj.poner("—" if not fecha_ms else "0", cuando)
            else:
                tj.poner(f"{mv.fmt_monto(s.total, 2)}",
                         f"Libre {mv.fmt_monto(s.libre)} · bloqueado {mv.fmt_monto(s.bloqueado)}")
        usdts = [s for s in saldos if s.activo == "USDT"]
        if fecha_ms:
            libre = sum((s.libre for s in usdts), mv.CERO)
            bloq = sum((s.bloqueado for s in usdts), mv.CERO)
            self.tj_saldo_total.poner(mv.fmt_monto(libre + bloq, 2),
                                      f"Libre {mv.fmt_monto(libre)} · bloqueado {mv.fmt_monto(bloq)}")
        else:
            self.tj_saldo_total.poner("—", cuando)
        otros = [s for s in saldos if s.activo != "USDT"]
        if otros:
            agrupado: dict[str, mv.Decimal] = {}
            for s in otros:
                agrupado[s.activo] = agrupado.get(s.activo, mv.CERO) + s.total
            principales = sorted(agrupado.items())[:6]
            self.tj_saldo_otros.poner(f"{len(agrupado)} activo(s)",
                                      " · ".join(f"{mv.fmt_monto(v)} {a}" for a, v in principales))
        else:
            self.tj_saldo_otros.poner("—" if not fecha_ms else "Ninguno", cuando)

    def leer_filtro_cuenta(self) -> mv.Filtro:
        """Filtro de la interfaz. Lanza ``ValueError`` con mensaje claro si una fecha está mal."""
        desde = self.var_f_desde.get().strip()
        hasta = self.var_f_hasta.get().strip()
        desde_ms = mv.fecha_a_ms(desde) if desde else None
        hasta_ms = mv.fecha_a_ms(hasta, fin_del_dia=True) if hasta else None
        if desde_ms is not None and hasta_ms is not None and desde_ms > hasta_ms:
            raise ValueError("La fecha «Desde» es posterior a «Hasta».")
        tipo, activo = self.var_f_tipo.get(), self.var_f_activo.get()
        return mv.Filtro(direccion=OPCIONES_DIRECCION.get(self.var_f_dir.get()),
                         categoria=None if tipo in ("", TODOS) else tipo,
                         activo=None if activo in ("", TODAS) else activo,
                         desde_ms=desde_ms, hasta_ms=hasta_ms)

    def aplicar_filtros_cuenta(self, silencioso: bool = False):
        try:
            filtro = self.leer_filtro_cuenta()
        except ValueError as e:
            if not silencioso:
                self._error("Filtro no válido", str(e))
            return
        try:
            movs = self.base_mov.consultar(filtro)
        except Exception as e:
            self.var_estado_cuenta.set(cr.sanitizar(f"No se pudo leer la base local ({e.__class__.__name__})."))
            movs = []
        self.movs_filtrados = movs
        self.tree_mov.delete(*self.tree_mov.get_children())
        for m in movs:
            com = f"{mv.fmt_monto(m.comision)} {m.moneda_comision}" if m.comision else "0"
            activo = f"{m.activo} · {m.par}" if m.par and m.fuente in ("p2p", "spot", "convert") else m.activo
            etiqueta = {mv.ENTRADA: "entrada", mv.SALIDA: "salida"}.get(m.direccion, "interno")
            self.tree_mov.insert("", "end", iid=m.uid, tags=(etiqueta if m.cuenta_en_totales else "no_suma",),
                                 values=(m.fecha_texto, mv.TEXTO_DIRECCION[m.direccion], m.categoria, activo,
                                         mv.fmt_monto(m.monto_bruto), com, mv.fmt_monto(m.monto_neto),
                                         m.estado, m.id_ref))
        self._mostrar_totales(movs, filtro.activo)

    def _mostrar_totales(self, movs, activo: str | None):
        t = mv.calcular_totales(movs)
        self.tj_tot_entradas.poner(*_resumen_monedas(t.entradas, activo), color=VERDE)
        self.tj_tot_salidas.poner(*_resumen_monedas(t.salidas, activo), color=ROJO)
        valor, detalle = _resumen_monedas(t.comisiones, activo)
        self.tj_tot_comisiones.poner(valor, detalle)
        cop = ""
        if t.cop_pagados_p2p or t.cop_recibidos_p2p:
            cop = (f"\nP2P en pesos: pagó $ {mv.fmt_monto(t.cop_pagados_p2p, 0)} y recibió "
                   f"$ {mv.fmt_monto(t.cop_recibidos_p2p, 0)}.")
        self.tj_tot_entradas.lbl_detalle.configure(
            text=(self.tj_tot_entradas.lbl_detalle.cget("text") + cop).strip())
        self.var_nota_cuenta.set(f"{t.n_movimientos} movimientos con estos filtros ({t.n_en_totales} suman a "
                                 f"los totales). {self._nota_base}")

    def limpiar_filtros_cuenta(self):
        self.var_f_dir.set(TODOS)
        self.var_f_tipo.set(TODOS)
        self.var_f_activo.set(TODAS)
        self.var_f_desde.set("")
        self.var_f_hasta.set("")
        self.aplicar_filtros_cuenta()

    # ------------------------------------------------------------- sincronización
    def sincronizar_movimientos(self, base: mv.BaseMovimientos | None = None, **kw):
        """Descarga saldos y movimientos en un hilo (la ventana no se congela)."""
        if self._sincronizando:
            return
        self._sincronizando = True
        self._cancelar_sync = cancelar = threading.Event()
        self.btn_sync.state(["disabled"])
        self.btn_cancelar_sync.state(["!disabled"])
        self.var_prog_cuenta.set(0.0)
        self.var_estado_cuenta.set("Iniciando sincronización...")
        base = base or self.base_mov
        cola = self._cola

        def progreso(texto, fraccion):
            cola.put(("cuenta_progreso", (texto, fraccion)))

        def trabajo():
            try:
                res = mv.sincronizar_configuracion(base=base, progreso=progreso, cancelar=cancelar, **kw)
            except Exception as e:  # nunca debería pasar: sincronizar_configuracion no lanza
                res = mv.ResultadoSync(False, cr.sanitizar(f"Error inesperado ({e.__class__.__name__})."))
            cola.put(("cuenta_fin", res))

        threading.Thread(target=trabajo, daemon=True).start()

    def cancelar_sincronizacion(self):
        if self._cancelar_sync is not None:
            self._cancelar_sync.set()
            self.var_estado_cuenta.set("Cancelando... (se conserva lo ya descargado)")

    def _progreso_cuenta(self, datos):
        texto, fraccion = datos
        self.var_prog_cuenta.set(fraccion)
        self.var_estado_cuenta.set(texto)

    def _fin_sync_cuenta(self, res: mv.ResultadoSync):
        self._sincronizando = False
        self.btn_sync.state(["!disabled"])
        self.btn_cancelar_sync.state(["disabled"])
        self.var_prog_cuenta.set(1.0 if res.ok else 0.0)
        texto = res.mensaje
        if res.avisos:
            texto += " Avisos: " + " | ".join(res.avisos[:3])
            if len(res.avisos) > 3:
                texto += f" (+{len(res.avisos) - 3} más)"
        self.ultimo_resultado_sync = res
        self.var_estado_cuenta.set(cr.sanitizar(texto))
        self.recargar_cuenta()
        self._estado(cr.sanitizar(res.mensaje))

    # ------------------------------------------------------------- exportación
    def _exportar_movs(self, ruta, extension, nombre, funcion):
        if not self.movs_filtrados:
            if self.smoke:
                raise RuntimeError("No hay movimientos para exportar.")
            self._error("Exportar", "No hay movimientos con los filtros actuales.")
            return None
        ruta = ruta or filedialog.asksaveasfilename(
            parent=self, title="Exportar movimientos", defaultextension=extension,
            initialfile=f"movimientos{extension}", filetypes=[(nombre, f"*{extension}")])
        if not ruta:
            return None
        try:
            funcion(ruta, self.movs_filtrados)
        except OSError as e:
            self._error("No se pudo guardar", cr.sanitizar(str(e)))
            return None
        self._estado(f"Movimientos exportados ({len(self.movs_filtrados)}): {ruta}")
        return ruta

    def exportar_movimientos_csv(self, ruta: str | None = None) -> str | None:
        return self._exportar_movs(ruta, ".csv", "CSV (Excel)", mv.exportar_csv)

    def exportar_movimientos_xlsx(self, ruta: str | None = None) -> str | None:
        return self._exportar_movs(ruta, ".xlsx", "Libro de Excel", mv.exportar_xlsx)
