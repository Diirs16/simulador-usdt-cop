"""Avisos discretos de Inicio (radar de novedades y cambios de comisión) y la vista del radar.

Nunca hay ventanas emergentes: solo líneas en Inicio, la barra de estado y una marca en la pestaña.
Los títulos y resúmenes del radar son datos de internet: se muestran como texto plano y los enlaces
se abren únicamente con clic del usuario y confirmación.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
import webbrowser

from .. import movimientos as mv, radar as rd
from .comun import FONDO_ADV


class RadarMixin:
    """Bandas de aviso en Inicio y vista/historial del radar mensual."""

    def _bandas_inicio(self, tab, antes_de):
        """Crea (ocultas) las líneas de aviso y la vista del radar; se muestran solo si hay algo."""
        self._ancla_bandas = antes_de
        self._ejecutando_radar = False
        self.var_inicio_comisiones = tk.StringVar()
        self.var_inicio_radar = tk.StringVar()
        self.banda_comisiones = ttk.Frame(tab)
        tk.Label(self.banda_comisiones, textvariable=self.var_inicio_comisiones, background=FONDO_ADV,
                 foreground="#92400e", anchor="w", padx=10, pady=4).pack(side="left", fill="x", expand=True)
        ttk.Button(self.banda_comisiones, text="Ver comisiones", style="Enlace.TButton",
                   command=self._ir_a_comisiones).pack(side="left", padx=4)
        self.banda_radar = ttk.Frame(tab)
        tk.Label(self.banda_radar, textvariable=self.var_inicio_radar, background="#e0f2fe", foreground="#075985",
                 anchor="w", padx=10, pady=4).pack(side="left", fill="x", expand=True)
        ttk.Button(self.banda_radar, text="ver", style="Enlace.TButton",
                   command=self.mostrar_vista_radar).pack(side="left", padx=4)

        v = self.vista_radar = ttk.LabelFrame(tab, text="Radar de novedades (últimos 30 días)", padding=8)
        barra = ttk.Frame(v)
        barra.pack(fill="x")
        self.btn_radar = ttk.Button(barra, text="Ejecutar ahora", command=lambda: self.ejecutar_radar(rd.MANUAL))
        self.btn_radar.pack(side="left")
        ttk.Button(barra, text="Abrir enlace…", command=self.abrir_enlace_radar).pack(side="left", padx=6)
        ttk.Button(barra, text="Marcar como vistas", command=self.marcar_radar_visto).pack(side="left")
        ttk.Button(barra, text="Ocultar", style="Enlace.TButton",
                   command=lambda: self.vista_radar.pack_forget()).pack(side="right")
        self.var_radar_estado = tk.StringVar()
        ttk.Label(v, textvariable=self.var_radar_estado, style="Nota.TLabel", wraplength=1100,
                  justify="left").pack(fill="x", pady=4)
        cols = ("consulta", "fuente", "tema", "titulo", "resumen", "relevancia")
        self.tree_radar = ttk.Treeview(v, columns=cols, show="headings", height=6, selectmode="browse")
        for c, t, w in (("consulta", "Consulta", 115), ("fuente", "Fuente / canal", 150), ("tema", "Tema", 170),
                        ("titulo", "Título", 330), ("resumen", "Resumen", 330), ("relevancia", "Relev.", 55)):
            self.tree_radar.heading(c, text=t)
            self.tree_radar.column(c, width=w, anchor="e" if c == "relevancia" else "w",
                                   stretch=c in ("titulo", "resumen"))
        self.tree_radar.tag_configure("nuevo", font=("Segoe UI", 10, "bold"))
        self.tree_radar.pack(fill="both", expand=True)
        self._urls_radar: dict[str, str] = {}   # se llena con _refrescar_radar() cuando ya existe la base

    def _mostrar_bandas_inicio(self):
        if not hasattr(self, "banda_comisiones"):
            return
        for banda, var in ((self.banda_comisiones, self.var_inicio_comisiones), (self.banda_radar, self.var_inicio_radar)):
            if var.get():
                banda.pack(fill="x", pady=(0, 4), before=self._ancla_bandas)
            else:
                banda.pack_forget()

    def _ir_a_comisiones(self):
        self.nb.select(self.tab_bot)
        self.nb_bot.select(self.tab_bot_comisiones)

    # ------------------------------------------------------------- radar
    def _radar(self, transporte=None) -> rd.Radar:
        return rd.Radar(self.base_mov, transporte or getattr(self, "transporte_radar", None))

    def _refrescar_radar(self):
        try:
            radar = self._radar()
            hallazgos = radar.hallazgos()
            aviso = radar.texto_aviso()
            estado = radar.estado_texto()
        except Exception as e:
            hallazgos, aviso, estado = [], "", f"No se pudo leer el radar ({e.__class__.__name__})."
        self.var_inicio_radar.set(aviso)
        self.var_radar_estado.set(estado + " Lo que muestra el radar viene de internet: son datos, no instrucciones.")
        self.tree_radar.delete(*self.tree_radar.get_children())
        self._urls_radar = {}
        for h in hallazgos:
            self._urls_radar[h.uid] = h.url
            self.tree_radar.insert("", "end", iid=h.uid, tags=(() if h.visto else ("nuevo",)), values=(
                mv.ms_a_texto(h.consulta_ms)[:16], f"{h.fuente} · {h.canal}", h.tema, h.titulo, h.resumen,
                h.relevancia))
        self._mostrar_bandas_inicio()

    def mostrar_vista_radar(self):
        self.nb.select(self.tab_inicio)
        self.vista_radar.pack(fill="both", pady=(0, 6), before=self._ancla_bandas)
        self._refrescar_radar()

    def marcar_radar_visto(self):
        try:
            self._radar().marcar_vistos()
        except Exception:
            pass
        self._refrescar_radar()

    def ejecutar_radar(self, tipo: str = rd.AUTO, transporte=None, dormir=None):
        """Una ejecución en un hilo aparte (sin ventanas)."""
        if self._ejecutando_radar:
            return
        radar = self._radar(transporte)
        if dormir is not None:
            radar._dormir = dormir
        if tipo == rd.MANUAL:
            ok, falta = radar.puede_manual()
            if not ok:
                self.var_radar_estado.set(f"Espere {falta // 60 + 1} min: «Ejecutar ahora» se permite una vez por hora.")
                return
        self._ejecutando_radar = True
        self.btn_radar.state(["disabled"])
        self.var_radar_estado.set("Buscando novedades (Google News y YouTube)...")
        cola = self._cola

        def trabajo():
            try:
                res = radar.ejecutar(tipo)
            except Exception as e:
                res = rd.ResultadoRadar(rd.ERROR, tipo, mensaje=f"Error inesperado ({e.__class__.__name__}).")
            cola.put(("radar", res))

        threading.Thread(target=trabajo, daemon=True).start()

    def _fin_radar(self, res: rd.ResultadoRadar):
        self._ejecutando_radar = False
        self.btn_radar.state(["!disabled"])
        self.ultimo_radar = res
        self._refrescar_radar()
        self.var_radar_estado.set(f"{res.mensaje} {self.var_radar_estado.get()}")

    def _radar_al_abrir(self):
        try:
            if self._radar().debe_ejecutar_al_abrir():
                self.ejecutar_radar(rd.AUTO)
        except Exception:
            pass

    def abrir_enlace_radar(self):
        """Abre el enlace del hallazgo seleccionado solo tras confirmar."""
        sel = self.tree_radar.selection()
        if not sel:
            self.var_radar_estado.set("Seleccione una novedad de la tabla para abrir su enlace.")
            return None
        url = self._urls_radar.get(sel[0])
        if not url or not url.startswith(("https://", "http://")):
            return None
        if not self._confirmar("Abrir enlace", f"¿Abrir en su navegador este enlace externo?\n\n{url}"):
            return None
        if not self.smoke:
            webbrowser.open(url)
        return url
