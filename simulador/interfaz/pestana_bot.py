"""Pestaña «8 · Bot P2P»: asistente de precios en MODO SIMULACIÓN (nunca cambia anuncios en Binance).

Configuración a la izquierda; a la derecha el resultado («Por qué», semáforo de salud, agenda), la
tabla filtrada con descartes y el panel de comisiones vigentes y credenciales. La red solo se usa al
pulsar «Diagnosticar ahora» (hilo aparte, respeta el límite de 10 s entre consultas) o «Revisar
comisiones ahora»; los resultados vuelven por ``self._cola``.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, InvalidOperation
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from .. import api, bot_p2p as bot, comisiones as com, credenciales as cr
from .comun import AMBAR, BLANCO, GRIS, ROJO, VERDE, MarcoDesplazable, escribir, icono_ayuda, texto_lectura
from .textos import AVISO_SIMULACION, AYUDAS_BOT

COLOR_SEMAFORO = {bot.VERDE: VERDE, bot.AMBAR: AMBAR, bot.ROJO: ROJO}
NOMBRE_SEMAFORO = {bot.VERDE: "● Verde", bot.AMBAR: "● Ámbar", bot.ROJO: "● Rojo"}
NOMBRE_ACCION_EM = {bot.MANTENER_PRECIO: "Mantener precio", bot.SUBIR_AL_PISO: "Ir al piso/techo",
                    bot.PAUSAR: "Pausar"}
NOMBRE_REFERENCIA = {bot.REF_ULTIMA: "Última operación", bot.REF_FIJA: "Fija"}
NOMBRE_POLITICA = {bot.ACEPTAR_CON_AVISO: "Aceptar con aviso", bot.DESCARTAR: "Descartar"}


def _inverso(d: dict) -> dict:
    return {v: k for k, v in d.items()}


def leer_decimal(texto: str, nombre: str, opcional: bool = False) -> Decimal | None:
    """Número en formato colombiano (``3.463,5``) o con punto decimal, a ``Decimal`` exacto."""
    t = (texto or "").strip()
    for ch in ("$", " ", " ", "%", "COP", "USDT"):
        t = t.replace(ch, "")
    if not t:
        if opcional:
            return None
        raise ValueError(f"{nombre}: el campo está vacío.")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1 or (t.count(".") == 1 and len(t.partition(".")[2]) == 3 and len(t) > 4):
        t = t.replace(".", "")
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise ValueError(f"{nombre}: «{texto}» no es un número válido.") from None
    if not d.is_finite():
        raise ValueError(f"{nombre}: «{texto}» no es un número válido.")
    return d


def leer_entero(texto: str, nombre: str, opcional: bool = False) -> int | None:
    d = leer_decimal(texto, nombre, opcional)
    if d is None:
        return None
    if d != d.to_integral_value():
        raise ValueError(f"{nombre}: debe ser un número entero.")
    return int(d)


def dec_a_texto(d: Decimal | None) -> str:
    if d is None:
        return ""
    s = format(d.normalize(), "f") if d != 0 else "0"
    entero, _, frac = s.partition(".")
    return f"{int(entero):,}".replace(",", ".") + (f",{frac}" if frac else "")


class BotMixin:
    """Asistente de precios P2P (simulación), comisiones vigentes y prueba de credenciales."""

    # ================================================================ construcción
    def _tab_bot(self):
        tab = ttk.Frame(self.nb, padding=(14, 10))
        self.nb.add(tab, text="8 · Bot P2P")
        self.tab_bot = tab
        self._diagnosticando = False
        self._revisando_comisiones = False
        self.ultima_decision: bot.Decision | None = None
        self.ruta_config_bot = None   # None = %LOCALAPPDATA%\SimuladorUSDT\datos\bot_config.json
        ttk.Label(tab, text="Asistente de precios P2P (simulación)", style="Seccion.TLabel").pack(anchor="w")
        tk.Label(tab, text="🛈 " + AVISO_SIMULACION, background="#dbeafe", foreground="#1e3a8a",
                 font=("Segoe UI", 10, "bold"), anchor="w", justify="left", padx=10, pady=6,
                 wraplength=1150).pack(fill="x", pady=(4, 6))

        cuerpo = ttk.PanedWindow(tab, orient="horizontal")
        cuerpo.pack(fill="both", expand=True)
        izq = MarcoDesplazable(cuerpo)
        der = ttk.Frame(cuerpo)
        cuerpo.add(izq, weight=2)
        cuerpo.add(der, weight=3)
        self._bot_config_ui(izq.interior)
        self._bot_resultado_ui(der)
        config, avisos = bot.cargar_config(self.ruta_config_bot) if not self.smoke else (bot.ConfigBot(), [])
        self.poner_config_bot(config)
        if avisos:
            self.var_bot_estado.set(" ".join(avisos))
        self._refrescar_salud_bot()
        self._refrescar_comisiones()

    def _campo(self, padre, fila, etiqueta, var, ayuda, ancho=12, valores=None):
        ttk.Label(padre, text=etiqueta).grid(row=fila, column=0, sticky="w", pady=2)
        if valores is not None:
            w = ttk.Combobox(padre, textvariable=var, values=valores, state="readonly", width=ancho + 4)
        else:
            w = ttk.Entry(padre, textvariable=var, width=ancho, justify="right")
        w.grid(row=fila, column=1, sticky="w", padx=4, pady=2)
        icono_ayuda(padre, AYUDAS_BOT[ayuda]).grid(row=fila, column=2, sticky="w")
        return w

    def _bot_config_ui(self, padre):
        v = self.vars_bot = {}
        for nombre in ("modo", "metodo", "monto", "monto_min", "monto_max", "referencia", "precio_ref",
                       "precio_actual", "rol", "comision_maker", "comision_taker", "gmf", "margen_min",
                       "margen_proteccion", "diferencia_min", "incremento", "agresividad", "activas", "minutos",
                       "em_minutos", "em_accion", "frec_modo", "frec_intervalo", "frec_min", "frec_max",
                       "frec_cmin", "frec_cmax", "finalizacion", "ordenes_min", "antiguedad", "politica",
                       "desvio", "rango_pct", "rango_min", "liquidez", "btc", "antiguedad_exigida", "excluir"):
            v[nombre] = tk.StringVar()
        self.vars_niveles = [(tk.StringVar(), tk.StringVar()) for _ in range(3)]

        g = ttk.LabelFrame(padre, text="Mi anuncio", padding=8)
        g.pack(fill="x", pady=(0, 6))
        self._campo(g, 0, "Modo", v["modo"], "modo", valores=list(bot.MODOS))
        self._campo(g, 1, "Método de pago", v["metodo"], "metodo", valores=list(api.METODOS_PAGO))
        self._campo(g, 2, "Monto objetivo (COP)", v["monto"], "monto")
        self._campo(g, 3, "Mínimo (COP)", v["monto_min"], "monto_min")
        self._campo(g, 4, "Máximo (COP)", v["monto_max"], "monto_max")
        self._campo(g, 5, "Precio actual de mi anuncio", v["precio_actual"], "precio_actual")
        self._campo(g, 6, "Mi apodo (excluir)", v["excluir"], "excluir", ancho=14)

        g = ttk.LabelFrame(padre, text="Referencia, comisión y márgenes", padding=8)
        g.pack(fill="x", pady=6)
        self._campo(g, 0, "Referencia", v["referencia"], "referencia", valores=list(NOMBRE_REFERENCIA.values()))
        self._campo(g, 1, "Precio de referencia", v["precio_ref"], "precio_ref")
        self._campo(g, 2, "Rol", v["rol"], "rol", valores=list(bot.ROLES))
        self._campo(g, 3, "Comisión maker propia (%)", v["comision_maker"], "comision_maker")
        self._campo(g, 4, "Comisión taker propia (USDT)", v["comision_taker"], "comision_taker")
        self._campo(g, 5, "4x1000 (%)", v["gmf"], "gmf")
        self._campo(g, 6, "Margen mínimo (%)", v["margen_min"], "margen_min")
        self._campo(g, 7, "Margen de protección (%)", v["margen_proteccion"], "margen_proteccion")
        self._campo(g, 8, "Diferencia mínima (COP)", v["diferencia_min"], "diferencia_min")
        self._campo(g, 9, "Ventaja frente al rival (COP)", v["incremento"], "incremento")

        g = ttk.LabelFrame(padre, text="Agresividad y emergencia", padding=8)
        g.pack(fill="x", pady=6)
        self._campo(g, 0, "Agresividad", v["agresividad"], "agresividad",
                    valores=[bot.NOMBRE_AGRESIVIDAD[a] for a in bot.AGRESIVIDADES])
        niveles = ttk.Frame(g)
        niveles.grid(row=1, column=0, columnspan=3, sticky="w", pady=2)
        for i, (act, pos) in enumerate(self.vars_niveles):
            ttk.Label(niveles, text=f"Nivel {i + 1}: desde").grid(row=i, column=0, sticky="w")
            ttk.Entry(niveles, textvariable=act, width=4, justify="right").grid(row=i, column=1, padx=2)
            ttk.Label(niveles, text="órdenes → posición #").grid(row=i, column=2, sticky="w")
            ttk.Entry(niveles, textvariable=pos, width=4, justify="right").grid(row=i, column=3, padx=2)
        icono_ayuda(niveles, AYUDAS_BOT["niveles"]).grid(row=0, column=4, padx=4)
        self._campo(g, 2, "Órdenes activas (vacío = base)", v["activas"], "activas")
        self._campo(g, 3, "Minutos sin órdenes (vacío = base)", v["minutos"], "minutos")
        self._campo(g, 4, "Emergencia tras (min sin órdenes)", v["em_minutos"], "emergencia")
        self._campo(g, 5, "Acción de emergencia", v["em_accion"], "emergencia",
                    valores=list(NOMBRE_ACCION_EM.values()))

        g = ttk.LabelFrame(padre, text="Frecuencia (solo proyección)", padding=8)
        g.pack(fill="x", pady=6)
        self._campo(g, 0, "Modo", v["frec_modo"], "frecuencia", valores=list(bot.FRECUENCIAS))
        self._campo(g, 1, "Fijo: cada (s)", v["frec_intervalo"], "frecuencia")
        self._campo(g, 2, "Humano: espera mín. (s)", v["frec_min"], "frecuencia")
        self._campo(g, 3, "Humano: espera máx. (s)", v["frec_max"], "frecuencia")
        self._campo(g, 4, "Humano: cambio mín. (COP)", v["frec_cmin"], "frecuencia")
        self._campo(g, 5, "Humano: cambio máx. (COP)", v["frec_cmax"], "frecuencia")

        g = ttk.LabelFrame(padre, text="Filtros de contraparte y de anuncios maliciosos", padding=8)
        g.pack(fill="x", pady=6)
        self._campo(g, 0, "Finalización mínima (%)", v["finalizacion"], "finalizacion")
        self._campo(g, 1, "Órdenes mínimas en el mes", v["ordenes_min"], "ordenes_min")
        self._campo(g, 2, "Antigüedad mínima (días)", v["antiguedad"], "antiguedad")
        self._campo(g, 3, "Si el dato falta", v["politica"], "politica", valores=list(NOMBRE_POLITICA.values()))
        self._campo(g, 4, "Precio anómalo: desvío máx. (%)", v["desvio"], "desvio")
        self._campo(g, 5, "Rango estrecho (%)", v["rango_pct"], "rango_pct")
        self._campo(g, 6, "Rango mínimo (COP)", v["rango_min"], "rango_min")
        self._campo(g, 7, "Liquidez mínima (USDT)", v["liquidez"], "liquidez")
        self._campo(g, 8, "Holding de BTC exigido máx.", v["btc"], "btc")
        self._campo(g, 9, "Antigüedad exigida máx. (días)", v["antiguedad_exigida"], "antiguedad_exigida")

        botones = ttk.Frame(padre)
        botones.pack(fill="x", pady=(6, 4))
        ttk.Button(botones, text="Guardar configuración", command=self.guardar_config_bot).pack(side="left")
        ttk.Button(botones, text="Valores por defecto", command=self.restablecer_config_bot).pack(side="left", padx=6)

    def _bot_resultado_ui(self, padre):
        barra = ttk.Frame(padre)
        barra.pack(fill="x")
        self.btn_diagnosticar = ttk.Button(barra, text="Diagnosticar ahora", style="Accion.TButton",
                                           command=self.diagnosticar_bot)
        self.btn_diagnosticar.pack(side="left")
        self.lbl_semaforo = tk.Label(barra, text="●", font=("Segoe UI", 11, "bold"), background="#f3f4f6",
                                     foreground=GRIS)
        self.lbl_semaforo.pack(side="left", padx=(12, 2))
        self.var_bot_salud = tk.StringVar()
        ttk.Label(barra, textvariable=self.var_bot_salud, style="Nota.TLabel").pack(side="left")
        icono_ayuda(barra, AYUDAS_BOT["salud"]).pack(side="left", padx=4)
        self.var_bot_estado = tk.StringVar(value="Pulse «Diagnosticar ahora» o pegue precios a mano.")
        ttk.Label(padre, textvariable=self.var_bot_estado, style="Nota.TLabel", wraplength=700,
                  justify="left").pack(fill="x", pady=(4, 4))

        self.nb_bot = ttk.Notebook(padre)
        self.nb_bot.pack(fill="both", expand=True)

        # --- Resultado
        res = ttk.Frame(self.nb_bot, padding=8)
        self.nb_bot.add(res, text="Resultado y «Por qué»")
        self.var_bot_precio = tk.StringVar(value="—")
        fila = ttk.Frame(res)
        fila.pack(fill="x")
        ttk.Label(fila, text="Precio recomendado:", style="Negrita.TLabel").pack(side="left")
        tk.Label(fila, textvariable=self.var_bot_precio, font=("Segoe UI", 16, "bold"), background="#f3f4f6",
                 foreground="#1d4ed8").pack(side="left", padx=8)
        self.txt_bot_porque = texto_lectura(res, alto=12)
        self.txt_bot_porque.pack(fill="both", expand=True, pady=(6, 4))
        ttk.Label(res, text="Agenda proyectada (no se ejecuta sola)", style="Negrita.TLabel").pack(anchor="w")
        self.var_bot_agenda = tk.StringVar(value="—")
        ttk.Label(res, textvariable=self.var_bot_agenda, style="Nota.TLabel", wraplength=680,
                  justify="left").pack(fill="x")
        manual = ttk.LabelFrame(res, text="Respaldo manual: precios de los rivales", padding=6)
        manual.pack(fill="x", pady=(6, 0))
        self.txt_bot_manual = tk.Text(manual, height=3, width=40, font=("Consolas", 10))
        self.txt_bot_manual.pack(side="left", fill="x", expand=True)
        lado = ttk.Frame(manual)
        lado.pack(side="left", padx=6)
        ttk.Button(lado, text="Calcular con estos precios", command=self.diagnosticar_manual).pack()
        icono_ayuda(lado, AYUDAS_BOT["manual"]).pack(pady=4)

        # --- Anuncios
        anuncios = ttk.Frame(self.nb_bot, padding=8)
        self.nb_bot.add(anuncios, text="Anuncios y descartes")
        ttk.Label(anuncios, text="Tabla filtrada (posición simulada)", style="Negrita.TLabel").pack(anchor="w")
        cols = ("pos", "precio", "rango", "disp", "apodo", "fin", "ordenes")
        self.tree_bot = ttk.Treeview(anuncios, columns=cols, show="headings", height=8)
        for c, t, w, a in (("pos", "#", 40, "e"), ("precio", "Precio", 90, "e"), ("rango", "Rango (COP)", 170, "w"),
                           ("disp", "USDT", 80, "e"), ("apodo", "Anunciante", 150, "w"),
                           ("fin", "Finaliz.", 70, "e"), ("ordenes", "Órdenes/mes", 90, "e")):
            self.tree_bot.heading(c, text=t)
            self.tree_bot.column(c, width=w, anchor=a, stretch=c == "apodo")
        self.tree_bot.tag_configure("yo", background="#dbeafe", font=("Segoe UI", 10, "bold"))
        self.tree_bot.pack(fill="both", expand=True)
        ttk.Label(anuncios, text="Descartados y motivo", style="Negrita.TLabel").pack(anchor="w", pady=(6, 0))
        cols = ("codigo", "precio", "apodo", "motivo")
        self.tree_bot_desc = ttk.Treeview(anuncios, columns=cols, show="headings", height=6)
        for c, t, w, a in (("codigo", "Código", 130, "w"), ("precio", "Precio", 90, "e"),
                           ("apodo", "Anunciante", 130, "w"), ("motivo", "Motivo", 380, "w")):
            self.tree_bot_desc.heading(c, text=t)
            self.tree_bot_desc.column(c, width=w, anchor=a, stretch=c == "motivo")
        self.tree_bot_desc.pack(fill="both", expand=True)

        # --- Comisiones y credenciales
        cc = ttk.Frame(self.nb_bot, padding=8)
        self.nb_bot.add(cc, text="Comisiones vigentes y clave")
        self.tab_bot_comisiones = cc
        cab = ttk.Frame(cc)
        cab.pack(fill="x")
        ttk.Label(cab, text="Comisiones vigentes (USDT/COP, Sección P2P)", style="Negrita.TLabel").pack(side="left")
        icono_ayuda(cab, AYUDAS_BOT["comisiones"]).pack(side="left", padx=4)
        self.var_com_vigentes = tk.StringVar()
        ttk.Label(cc, textvariable=self.var_com_vigentes, wraplength=680, justify="left").pack(fill="x", pady=4)
        self.var_com_estado = tk.StringVar()
        ttk.Label(cc, textvariable=self.var_com_estado, style="Nota.TLabel", wraplength=680,
                  justify="left").pack(fill="x")
        self.var_com_observada = tk.StringVar()
        ttk.Label(cc, textvariable=self.var_com_observada, style="Nota.TLabel", wraplength=680,
                  justify="left").pack(fill="x", pady=(2, 4))
        self.var_com_cambio = tk.StringVar()
        ttk.Label(cc, textvariable=self.var_com_cambio, style="Adv.TLabel", wraplength=680,
                  justify="left").pack(fill="x")
        acciones = ttk.Frame(cc)
        acciones.pack(fill="x", pady=6)
        self.btn_revisar_com = ttk.Button(acciones, text="Revisar comisiones ahora",
                                          command=lambda: self.revisar_comisiones(manual=True))
        self.btn_revisar_com.pack(side="left")
        ttk.Button(acciones, text="Actualizar valores por defecto…",
                   command=self.actualizar_defaults_comision).pack(side="left", padx=6)
        ttk.Button(acciones, text="Abrir página de Binance…", style="Enlace.TButton",
                   command=self.abrir_pagina_comisiones).pack(side="left")
        ttk.Separator(cc).pack(fill="x", pady=8)
        ttk.Label(cc, text="Clave de Binance (solo lectura)", style="Negrita.TLabel").pack(anchor="w")
        fila = ttk.Frame(cc)
        fila.pack(fill="x", pady=4)
        ttk.Button(fila, text="Probar credenciales", command=self.probar_credenciales).pack(side="left")
        ttk.Label(cc, textvariable=self.var_estado_cred, style="Nota.TLabel", wraplength=680,
                  justify="left").pack(fill="x")

    # ================================================================ configuración
    def poner_config_bot(self, c: bot.ConfigBot):
        v = self.vars_bot
        v["modo"].set(c.modo)
        v["metodo"].set(c.metodo_pago)
        v["monto"].set(dec_a_texto(c.monto_objetivo_cop))
        v["monto_min"].set(dec_a_texto(c.monto_min_cop))
        v["monto_max"].set(dec_a_texto(c.monto_max_cop))
        v["referencia"].set(NOMBRE_REFERENCIA[c.referencia])
        v["precio_ref"].set(dec_a_texto(c.precio_ref))
        v["rol"].set(c.rol)
        v["comision_maker"].set(dec_a_texto(c.comision_maker_pct))
        v["comision_taker"].set(dec_a_texto(c.comision_taker_fija_usdt))
        v["gmf"].set(dec_a_texto(c.gmf_pct))
        v["margen_min"].set(dec_a_texto(c.margen_min_pct))
        v["margen_proteccion"].set(dec_a_texto(c.margen_proteccion_pct))
        v["diferencia_min"].set(dec_a_texto(c.diferencia_min_cop))
        v["incremento"].set(dec_a_texto(c.incremento_cop))
        v["agresividad"].set(bot.NOMBRE_AGRESIVIDAD[c.agresividad])
        for (act, pos), (a, p) in zip(self.vars_niveles, c.niveles):
            act.set(str(a))
            pos.set(str(p))
        v["activas"].set("" if c.ordenes_activas_manual is None else str(c.ordenes_activas_manual))
        v["minutos"].set("" if c.minutos_sin_ordenes_manual is None else str(c.minutos_sin_ordenes_manual))
        v["em_minutos"].set(str(c.emergencia.minutos_sin_ordenes))
        v["em_accion"].set(NOMBRE_ACCION_EM[c.emergencia.accion])
        f = c.frecuencia
        v["frec_modo"].set(f.modo)
        v["frec_intervalo"].set(str(f.intervalo_s))
        v["frec_min"].set(str(f.min_s))
        v["frec_max"].set(str(f.max_s))
        v["frec_cmin"].set(dec_a_texto(f.cambio_min_cop))
        v["frec_cmax"].set(dec_a_texto(f.cambio_max_cop))
        fl = c.filtros
        v["finalizacion"].set(dec_a_texto(fl.finalizacion_min_pct))
        v["ordenes_min"].set(str(fl.ordenes_min))
        v["antiguedad"].set(str(fl.antiguedad_min_dias))
        v["politica"].set(NOMBRE_POLITICA[fl.desconocido_politica])
        v["desvio"].set(dec_a_texto(fl.desvio_precio_pct))
        v["rango_pct"].set(dec_a_texto(fl.rango_estrecho_pct))
        v["rango_min"].set(dec_a_texto(fl.rango_min_cop))
        v["liquidez"].set(dec_a_texto(fl.liquidez_min_usdt))
        v["btc"].set(dec_a_texto(fl.btc_holding_max))
        v["antiguedad_exigida"].set(str(fl.antiguedad_exigida_max_dias))
        v["excluir"].set(c.excluir_apodo)
        v["precio_actual"].set(v["precio_actual"].get())

    def leer_config_bot(self) -> bot.ConfigBot:
        """Lee y valida la configuración. Lanza ``ValueError`` con mensajes sencillos."""
        v = self.vars_bot
        d, e = leer_decimal, leer_entero
        agresividad = _inverso(bot.NOMBRE_AGRESIVIDAD).get(v["agresividad"].get(), bot.BALANCEADO)
        niveles = tuple((e(a.get(), f"Nivel {i + 1}: órdenes"), e(p.get(), f"Nivel {i + 1}: posición"))
                        for i, (a, p) in enumerate(self.vars_niveles))
        c = bot.ConfigBot(
            modo=v["modo"].get(), metodo_pago=v["metodo"].get(),
            monto_objetivo_cop=d(v["monto"].get(), "Monto objetivo"),
            monto_min_cop=d(v["monto_min"].get(), "Mínimo"), monto_max_cop=d(v["monto_max"].get(), "Máximo"),
            referencia=_inverso(NOMBRE_REFERENCIA).get(v["referencia"].get(), bot.REF_ULTIMA),
            precio_ref=d(v["precio_ref"].get(), "Precio de referencia", opcional=True),
            rol=v["rol"].get(), comision_maker_pct=d(v["comision_maker"].get(), "Comisión maker", opcional=True),
            comision_taker_fija_usdt=d(v["comision_taker"].get(), "Comisión taker", opcional=True),
            gmf_pct=d(v["gmf"].get() or "0", "4x1000"), margen_min_pct=d(v["margen_min"].get(), "Margen mínimo"),
            margen_proteccion_pct=d(v["margen_proteccion"].get(), "Margen de protección"),
            diferencia_min_cop=d(v["diferencia_min"].get(), "Diferencia mínima"),
            incremento_cop=d(v["incremento"].get(), "Ventaja"), agresividad=agresividad, niveles=niveles,
            ordenes_activas_manual=e(v["activas"].get(), "Órdenes activas", opcional=True),
            minutos_sin_ordenes_manual=e(v["minutos"].get(), "Minutos sin órdenes", opcional=True),
            excluir_apodo=v["excluir"].get().strip(),
            emergencia=bot.EmergenciaBot(minutos_sin_ordenes=e(v["em_minutos"].get(), "Emergencia: minutos"),
                                         accion=_inverso(NOMBRE_ACCION_EM).get(v["em_accion"].get(),
                                                                               bot.MANTENER_PRECIO)),
            frecuencia=bot.FrecuenciaBot(
                modo=v["frec_modo"].get(), intervalo_s=e(v["frec_intervalo"].get(), "Intervalo fijo"),
                min_s=e(v["frec_min"].get(), "Espera mínima"), max_s=e(v["frec_max"].get(), "Espera máxima"),
                cambio_min_cop=d(v["frec_cmin"].get(), "Cambio mínimo"),
                cambio_max_cop=d(v["frec_cmax"].get(), "Cambio máximo")),
            filtros=bot.FiltrosBot(
                finalizacion_min_pct=d(v["finalizacion"].get(), "Finalización mínima"),
                ordenes_min=e(v["ordenes_min"].get(), "Órdenes mínimas"),
                antiguedad_min_dias=e(v["antiguedad"].get(), "Antigüedad mínima"),
                desconocido_politica=_inverso(NOMBRE_POLITICA).get(v["politica"].get(), bot.ACEPTAR_CON_AVISO),
                desvio_precio_pct=d(v["desvio"].get(), "Desvío de precio"),
                rango_estrecho_pct=d(v["rango_pct"].get(), "Rango estrecho"),
                rango_min_cop=d(v["rango_min"].get(), "Rango mínimo"),
                liquidez_min_usdt=d(v["liquidez"].get(), "Liquidez mínima"),
                btc_holding_max=d(v["btc"].get(), "Holding de BTC"),
                antiguedad_exigida_max_dias=e(v["antiguedad_exigida"].get(), "Antigüedad exigida")))
        errores = bot.validar_config(c)
        if errores:
            raise ValueError("\n".join(errores))
        return c

    def guardar_config_bot(self):
        try:
            ruta = bot.guardar_config(self.leer_config_bot(), self.ruta_config_bot)
        except (ValueError, OSError) as e:
            self._error("Configuración del asistente", str(e))
            return None
        self.var_bot_estado.set(f"Configuración guardada en {ruta} (sin datos de la clave).")
        return ruta

    def restablecer_config_bot(self):
        self.poner_config_bot(bot.ConfigBot())
        self.vars_bot["precio_actual"].set("")
        self.var_bot_estado.set("Valores por defecto restablecidos (no se guardaron todavía).")

    # ================================================================ diagnóstico
    def _ahora_ms(self) -> int:
        return int(time.time() * 1000)

    def diagnosticar_bot(self, transporte=None, limitador=api.LIMITADOR_P2P):
        """Consulta el mercado en un hilo (una vez por lado, ≥10 s entre consultas)."""
        if self._diagnosticando:
            return
        try:
            config = self.leer_config_bot()
        except ValueError as e:
            self._error("Revise la configuración", str(e))
            return
        self._diagnosticando = True
        self.btn_diagnosticar.state(["disabled"])
        self.var_bot_estado.set("Consultando anuncios P2P (endpoint público no oficial)...")
        cola = self._cola
        transporte = transporte or api._post_p2p

        def trabajo():
            try:
                res = bot.consultar_mercado(config, transporte, limitador)
            except Exception as e:  # consultar_mercado no lanza; defensa
                res = bot.ResultadoMercado(error=f"Error inesperado ({e.__class__.__name__}).")
            cola.put(("bot_mercado", (config, res)))

        threading.Thread(target=trabajo, daemon=True).start()

    def _fin_diagnostico_bot(self, datos):
        config, res = datos
        self._diagnosticando = False
        self.btn_diagnosticar.state(["!disabled"])
        ahora = self._ahora_ms()
        if not res.ok:
            if "Espere" not in res.error:
                try:
                    bot.registrar_consulta(self.base_mov, False, ahora, error=res.error)
                except Exception:
                    pass
            self.var_bot_estado.set(f"Sin datos del mercado: {res.error} Puede pegar precios a mano abajo.")
            self._refrescar_salud_bot()
            return
        self._calcular_y_mostrar(config, res.competidores, res.opuestos, ahora, origen="mercado", avisos=res.avisos)

    def diagnosticar_manual(self):
        try:
            config = self.leer_config_bot()
        except ValueError as e:
            self._error("Revise la configuración", str(e))
            return None
        anuncios, errores = bot.anuncios_desde_texto(self.txt_bot_manual.get("1.0", "end"), config.modo)
        if not anuncios:
            self._error("Precios a mano", "Pegue al menos un precio válido (uno por línea o separados por «;»).")
            return None
        avisos = [f"{len(errores)} valor(es) no se entendieron y se ignoraron."] if errores else []
        return self._calcular_y_mostrar(config, anuncios, None, self._ahora_ms(), origen="manual", avisos=avisos)

    def _datos_base(self, config: bot.ConfigBot, ahora: int):
        try:
            ref, _ = bot.referencia_desde_base(self.base_mov, config.modo)
            activas = bot.ordenes_activas_desde_base(self.base_mov, config.modo)
            minutos = bot.minutos_sin_ordenes_desde_base(self.base_mov, config.modo, ahora)
        except Exception:
            ref, activas, minutos = None, 0, None
        return ref, activas, minutos

    def _calcular_y_mostrar(self, config, competidores, opuestos, ahora, origen, avisos=()):
        try:
            precio_actual = leer_decimal(self.vars_bot["precio_actual"].get(), "Precio actual", opcional=True)
        except ValueError as e:
            self._error("Precio actual", str(e))
            return None
        ref, activas, minutos = self._datos_base(config, ahora)
        tarifas = self._vigilante().tarifas_vigentes()
        try:
            decision = bot.calcular_decision(competidores, config, precio_actual=precio_actual, precio_ref=ref,
                                             ordenes_activas=activas, minutos_sin_ordenes=minutos, tarifas=tarifas,
                                             opuestos=opuestos)
        except ValueError as e:
            self._error("No se pudo calcular", str(e))
            return None
        frecuencia_s = config.frecuencia.intervalo_s if config.frecuencia.modo == bot.FIJO else None
        try:
            texto_ejecutor = bot.EjecutorSimulado(self.base_mov).aplicar(decision, ahora)
            if origen == "mercado":
                bot.registrar_consulta(self.base_mov, True, ahora, decision=decision, frecuencia_s=frecuencia_s)
        except Exception as e:
            texto_ejecutor = cr.sanitizar(f"(no se pudo registrar en la base: {e.__class__.__name__})")
        self.ultima_decision = decision
        self._mostrar_decision(decision, config, ahora)
        fuente = "anuncios de Binance" if origen == "mercado" else "precios pegados a mano"
        extra = (" " + " ".join(avisos)) if avisos else ""
        self.var_bot_estado.set(f"Diagnóstico con {fuente}: {texto_ejecutor}{extra}")
        self._refrescar_salud_bot()
        return decision

    def _mostrar_decision(self, d: bot.Decision, config: bot.ConfigBot, ahora: int):
        self.var_bot_precio.set(f"$ {bot.fmt2(d.precio_final)} · {d.accion}"
                                if d.precio_final is not None else f"— · {d.accion}")
        partes = [(m.texto + "\n", ("adv",) if m.codigo in ("FRENO", "EMERGENCIA", "AVISO") else ())
                  for m in d.por_que]
        partes.append(("\nSimulación: nada de esto se envía a Binance.", ("nota",)))
        escribir(self.txt_bot_porque, partes)
        self.tree_bot.delete(*self.tree_bot.get_children())
        filas = list(d.tabla)
        pos_yo = d.posicion_simulada
        for i, a in enumerate(filas, start=1):
            if pos_yo is not None and i == pos_yo:
                self.tree_bot.insert("", "end", tags=("yo",), values=(
                    i, bot.fmt2(d.precio_final), "← su anuncio (simulado)", "", "", "", ""))
            self.tree_bot.insert("", "end", values=(
                i + (1 if pos_yo is not None and i >= pos_yo else 0), bot.fmt2(a.precio),
                "a mano" if a.manual else f"{bot.fmt2(a.min_cop)} – {bot.fmt2(a.max_cop)}",
                bot.fmt2(a.disponible_usdt) if a.disponible_usdt is not None else "",
                a.apodo, bot.fmt_pct(a.finalizacion, 1) if a.finalizacion is not None else "",
                a.ordenes_mes if a.ordenes_mes is not None else ""))
        if pos_yo is not None and pos_yo > len(filas):
            self.tree_bot.insert("", "end", tags=("yo",), values=(
                pos_yo, bot.fmt2(d.precio_final), "← su anuncio (simulado)", "", "", "", ""))
        self.tree_bot_desc.delete(*self.tree_bot_desc.get_children())
        for x in d.descartes:
            self.tree_bot_desc.insert("", "end", values=(x.codigo, bot.fmt2(x.anuncio.precio), x.anuncio.apodo,
                                                         x.texto))
        agenda = bot.proyectar_agenda(config.frecuencia, ahora, n=5)
        from .. import movimientos as mv
        self.var_bot_agenda.set(" · ".join(f"{mv.ms_a_texto(a.en_ms)[11:]} (+{a.espera_s} s, ±{bot.fmt2(a.cambio_cop)})"
                                           for a in agenda))

    def _refrescar_salud_bot(self):
        try:
            salud = bot.leer_salud(self.base_mov, self._ahora_ms())
        except Exception:
            salud = bot.SaludBot(bot.ROJO, 0, None, "", None, False, False, "No se pudo leer el estado.")
        self.lbl_semaforo.configure(foreground=COLOR_SEMAFORO[salud.semaforo])
        self.var_bot_salud.set(f"{NOMBRE_SEMAFORO[salud.semaforo]} · {salud.texto.split(': ', 1)[-1]}")
        self.salud_bot = salud

    # ================================================================ comisiones vigentes
    def _vigilante(self, transporte=None) -> com.VigilanteComisiones:
        return com.VigilanteComisiones(self.base_mov, transporte or getattr(self, "transporte_comisiones", None))

    def _refrescar_comisiones(self):
        try:
            v = self._vigilante()
            t = v.tarifas_vigentes()
            estado = v.estado_texto()
            aviso = v.texto_aviso()
            observada = v.texto_comision_observada()
        except Exception as e:
            t, estado, aviso, observada = com.TARIFAS_RESPALDO, cr.sanitizar(
                f"No se pudo leer la base ({e.__class__.__name__})."), "", ""
        origen = "valores de respaldo" if t is com.TARIFAS_RESPALDO else "última revisión"
        self.var_com_vigentes.set(
            f"Maker (publicar anuncio): {com.fmt_pct(t.maker_compra)} compra / {com.fmt_pct(t.maker_venta)} venta · "
            f"Taker (tomar anuncio): {com.fmt_num(t.taker_fija_compra_usdt)} / "
            f"{com.fmt_num(t.taker_fija_venta_usdt)} USDT fijos por orden"
            + (f" + {com.fmt_pct(t.taker_venta)}" if t.taker_venta else "")
            + f" · nivel {t.nivel} · {origen} ({t.fecha}).")
        self.var_com_estado.set(estado)
        self.var_com_observada.set(observada)
        self.var_com_cambio.set(aviso)
        self._marcar_aviso_comision(aviso)

    def _marcar_aviso_comision(self, aviso: str):
        """Marca discreta en la pestaña, en Inicio y en la barra de estado (nunca modal)."""
        try:
            self.nb.tab(self.tab_bot, text="8 · Bot P2P •" if aviso else "8 · Bot P2P")
        except tk.TclError:
            pass
        if hasattr(self, "var_inicio_comisiones"):
            self.var_inicio_comisiones.set(aviso)
            self._mostrar_bandas_inicio()
        if aviso and hasattr(self, "var_estado"):
            self._estado(aviso)

    def revisar_comisiones(self, manual: bool = False, transporte=None):
        """Una revisión en un hilo aparte (sin bloquear la ventana)."""
        if self._revisando_comisiones:
            return
        self._revisando_comisiones = True
        self.btn_revisar_com.state(["disabled"])
        self.var_com_estado.set("Revisando las comisiones P2P de Binance...")
        vigilante = self._vigilante(transporte)
        cola = self._cola

        def trabajo():
            try:
                res = vigilante.revisar(manual=manual)
            except Exception as e:
                res = com.ResultadoRevision(com.FORMATO, f"Error inesperado ({e.__class__.__name__}).")
            cola.put(("comisiones", res))

        threading.Thread(target=trabajo, daemon=True).start()

    def _fin_revision_comisiones(self, res: com.ResultadoRevision):
        self._revisando_comisiones = False
        self.btn_revisar_com.state(["!disabled"])
        self.ultima_revision_comisiones = res
        self._refrescar_comisiones()
        if res.estado not in (com.CAMBIOS,):
            self.var_com_estado.set(f"{res.mensaje} {self.var_com_estado.get()}")

    def _tick_comisiones(self):
        """Cada minuto mira si ya toca la revisión periódica (cada 6 h)."""
        try:
            if not self._revisando_comisiones and self._vigilante().debe_revisar():
                self.revisar_comisiones()
        except Exception:
            pass
        self.after(60_000, self._tick_comisiones)

    def _revisar_comisiones_al_abrir(self):
        try:
            if self._vigilante().debe_revisar_al_abrir():
                self.revisar_comisiones()
        except Exception:
            pass

    def _confirmar(self, titulo: str, mensaje: str) -> bool:
        if self.smoke:
            self.ultima_confirmacion = (titulo, mensaje)
            return True
        return messagebox.askyesno(titulo, mensaje, parent=self)

    def actualizar_defaults_comision(self):
        """Pone la comisión vigente en la pestaña Maker y en el asistente, CON confirmación."""
        try:
            v = self._vigilante()
            t = v.tarifas_vigentes()
        except Exception as e:
            self._error("Comisiones", cr.sanitizar(f"No se pudo leer la base ({e.__class__.__name__})."))
            return False
        ciclo = com.fmt_num(t.maker_ciclo_pct, 0)
        mensaje = (f"¿Usar las comisiones vigentes ({t.fecha})?\n\n"
                   f"• Pestaña «6 · Maker (COP)»: comisión de la plataforma {ciclo} % "
                   f"(maker {com.fmt_pct(t.maker_compra)} + {com.fmt_pct(t.maker_venta)}).\n"
                   "• Asistente P2P: se vacían las comisiones propias para usar las vigentes.\n\n"
                   "No cambia nada más.")
        if not self._confirmar("Actualizar valores por defecto", mensaje):
            return False
        self.var_mk_comision.set(ciclo)
        self.vars_bot["comision_maker"].set("")
        self.vars_bot["comision_taker"].set("")
        v.marcar_vistos()
        self._refrescar_comisiones()
        self._estado(f"Comisiones actualizadas: Maker {ciclo} % (ciclo), asistente con tarifas vigentes.")
        return True

    def abrir_pagina_comisiones(self):
        """Abre la página oficial solo tras confirmar (nunca sola)."""
        if not self._confirmar("Abrir enlace", f"¿Abrir en su navegador?\n\n{com.URL_PAGINA}"):
            return None
        if not self.smoke:
            webbrowser.open(com.URL_PAGINA)
        return com.URL_PAGINA
