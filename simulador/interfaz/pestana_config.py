"""Pestaña «1 · Mi configuración»: perfil rápido, cuenta de origen y parámetros agrupados."""

from __future__ import annotations

from dataclasses import fields
import tkinter as tk
from tkinter import ttk

from .. import motor
from ..motor import ESTADOS_CON_ADVERTENCIA, PARAM_INFO, Parametros, fmt_cop, fmt_num
from .comun import (AMBAR, FONDO, VERDE, Ayuda, MarcoDesplazable, icono_ayuda, leer_numero,
                    num_a_texto)
from .textos import (AYUDAS, CUENTA_MANUAL, GRUPOS, PERFIL_DAVI, PRESET_DEFECTO, PRESETS, UNIDADES,
                     estado_corto, etiqueta)

ANCHO_DOS_COLUMNAS = 1120


class ConfigMixin:
    """Construye y lee los parámetros del modelo de costos."""

    def _tab_config(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="1 · Mi configuración")
        self.tab_parametros = tab
        self.perfil_activo: str | None = None
        self.estados_activos: dict[str, dict] = {}

        ttk.Label(tab, text="¿Cómo va a operar?", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", text=(
            "Elija un perfil y la cuenta desde la que paga. Los valores de abajo se llenan solos; "
            "puede ajustar cualquiera. Pase el mouse sobre «?» para ver qué significa.")).pack(anchor="w")

        rapido = ttk.Frame(tab, style="Tarjeta.TFrame", padding=(14, 10))
        rapido.pack(fill="x", pady=(8, 6))
        rapido.columnconfigure(2, weight=1)
        self.var_preset = tk.StringVar(value=PRESET_DEFECTO)
        self.var_preset_desc = tk.StringVar(value=PRESETS[PRESET_DEFECTO][1])
        ttk.Label(rapido, text="Perfil", style="TarjetaTitulo.TLabel").grid(row=0, column=0, sticky="w")
        cmb = ttk.Combobox(rapido, textvariable=self.var_preset, values=list(PRESETS), state="readonly",
                           width=42)
        cmb.grid(row=0, column=1, sticky="w", padx=10)
        cmb.bind("<<ComboboxSelected>>", lambda _e: self.aplicar_preset())
        ttk.Label(rapido, textvariable=self.var_preset_desc, style="TarjetaNota.TLabel", wraplength=430,
                  justify="left").grid(row=0, column=2, sticky="w")

        ttk.Label(rapido, text="Cuenta que paga", style="TarjetaTitulo.TLabel").grid(
            row=1, column=0, sticky="w", pady=(8, 0))
        self.var_cuenta = tk.StringVar(value=CUENTA_MANUAL)
        self.cmb_cuenta = ttk.Combobox(rapido, textvariable=self.var_cuenta, state="readonly", width=42,
                                       values=[CUENTA_MANUAL] + list(motor.CUENTAS_GMF))
        self.cmb_cuenta.grid(row=1, column=1, sticky="w", padx=10, pady=(8, 0))
        self.cmb_cuenta.bind("<<ComboboxSelected>>", lambda _e: self.aplicar_cuenta())
        ttk.Label(rapido, style="TarjetaNota.TLabel", wraplength=430, justify="left",
                  text="Define cuánto puede mover al mes sin 4x1000: Daviplata 65 UVT, Davivienda marcada "
                       "como exenta 350 UVT, no marcada 0.").grid(row=1, column=2, sticky="w", pady=(8, 0))
        ttk.Button(rapido, text="↺ Volver a los valores del informe",
                   command=self.restablecer_parametros).grid(row=0, column=3, rowspan=2, padx=(10, 0))

        self.var_tope = tk.StringVar()
        self.var_tope_movs = tk.StringVar()
        ttk.Label(tab, textvariable=self.var_tope, style="Negrita.TLabel").pack(anchor="w", pady=(2, 0))
        ttk.Label(tab, textvariable=self.var_tope_movs, style="Adv.TLabel", wraplength=1100,
                  justify="left").pack(anchor="w")
        ttk.Label(tab, style="Nota.TLabel", text=(
            "✓ = dato verificado en el informe.  ⚠ = estimado o sin verificar: revíselo en su banco o "
            "plataforma, los resultados que dependan de él son orientativos.")).pack(anchor="w", pady=(2, 6))

        desplazable = MarcoDesplazable(tab)
        desplazable.pack(fill="both", expand=True)
        self._cont_grupos = desplazable.interior
        self._marcos_grupo: list[ttk.LabelFrame] = []
        self.vars_param: dict[str, tk.Variable] = {}
        self.lbl_estado: dict[str, tk.Label] = {}
        self._ayuda_param: dict[str, Ayuda] = {}
        defecto = Parametros()
        for titulo, descripcion, campos in GRUPOS:
            marco = ttk.LabelFrame(self._cont_grupos, text=titulo, padding=(12, 6, 12, 10))
            self._marcos_grupo.append(marco)
            ttk.Label(marco, text=descripcion, style="Nota.TLabel", wraplength=520,
                      justify="left").grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
            marco.columnconfigure(0, weight=1)
            for fila, nombre in enumerate(campos, start=1):
                self._fila_parametro(marco, fila, nombre, getattr(defecto, nombre))
        self._columnas_grupo = 0
        self._cont_grupos.bind("<Configure>", self._acomodar_grupos, add="+")
        self._acomodar_grupos()
        self._pintar_estados()
        self._actualizar_tope()

    def _fila_parametro(self, marco, fila: int, nombre: str, valor):
        """Una fila: nombre + «?», campo, unidad y estado de confianza."""
        cel = ttk.Frame(marco)
        cel.grid(row=fila, column=0, sticky="w", pady=3)
        ttk.Label(cel, text=etiqueta(nombre)).pack(side="left")
        ayuda = icono_ayuda(cel, "")
        ayuda.pack(side="left", padx=(6, 0))
        self._ayuda_param[nombre] = ayuda.ayuda
        if isinstance(valor, bool):
            var = tk.BooleanVar(value=valor)
            ttk.Checkbutton(marco, variable=var, text="Sí").grid(row=fila, column=1, sticky="w", padx=8)
        else:
            var = tk.StringVar(value=num_a_texto(valor))
            ttk.Entry(marco, textvariable=var, width=12, justify="right").grid(row=fila, column=1, padx=8)
        var.trace_add("write", lambda *_a: self._actualizar_tope())
        self.vars_param[nombre] = var
        ttk.Label(marco, text=UNIDADES.get(PARAM_INFO[nombre]["unidad"], PARAM_INFO[nombre]["unidad"]),
                  style="Nota.TLabel", width=13).grid(row=fila, column=2, sticky="w")
        self.lbl_estado[nombre] = tk.Label(marco, font=("Segoe UI", 9), anchor="w", width=20,
                                           background=FONDO)
        self.lbl_estado[nombre].grid(row=fila, column=3, sticky="w")

    def _acomodar_grupos(self, _e=None):
        """Dos columnas de grupos si hay espacio; una si la ventana es angosta."""
        ancho = self._cont_grupos.winfo_width()
        columnas = 2 if ancho >= ANCHO_DOS_COLUMNAS or ancho <= 1 else 1
        if columnas == self._columnas_grupo:
            return
        self._columnas_grupo = columnas
        for c in range(2):
            self._cont_grupos.columnconfigure(c, weight=1 if c < columnas else 0, uniform="g")
        for i, marco in enumerate(self._marcos_grupo):
            marco.grid(row=i // columnas, column=i % columnas, sticky="nsew", padx=6, pady=6)

    # ------------------------------------------------------------ estados
    def estado_param(self, nombre: str) -> tuple[str, str]:
        """Estado y nota vigentes de un parámetro (el perfil activo puede reemplazarlos)."""
        info = {**PARAM_INFO[nombre], **self.estados_activos.get(nombre, {})}
        return info["estado"], info["nota"]

    def _pintar_estados(self):
        """Muestra ✓/⚠ en cada parámetro y actualiza su ayuda con la nota del informe."""
        for nombre, lbl in self.lbl_estado.items():
            estado, nota = self.estado_param(nombre)
            adv = estado in ESTADOS_CON_ADVERTENCIA
            lbl.configure(text=estado_corto(estado), foreground=AMBAR if adv else VERDE)
            self._ayuda_param[nombre].texto = (f"{AYUDAS.get(nombre, '')}\n\nSegún el informe: {nota}\n"
                                               f"Confianza del dato: {estado}.").strip()

    def _actualizar_tope(self):
        """Resume el cupo libre de 4x1000 y el tope de la billetera."""
        try:
            uvt = leer_numero(self.vars_param["uvt"].get(), "UVT")
            n = leer_numero(self.vars_param["gmf_exento_uvt"].get(), "Tope")
            acum = leer_numero(self.vars_param["gmf_acumulado_mes_cop"].get(), "Acumulado")
            self.var_tope.set(f"Cupo mensual libre de 4x1000: {fmt_num(n, 0)} UVT = {fmt_cop(uvt * n)}"
                              f"  ·  le quedan {fmt_cop(max(0.0, uvt * n - acum))} este mes")
        except ValueError:
            self.var_tope.set("Cupo mensual libre de 4x1000: revise UVT, cupo y dinero ya movido.")
        try:
            uvt = leer_numero(self.vars_param["uvt"].get(), "UVT")
            tm = leer_numero(self.vars_param["tope_movimientos_uvt"].get(), "Tope movimientos")
            self.var_tope_movs.set(
                "" if tm <= 0 else
                f"⚠ Tope mensual de movimientos de la billetera (saldo, débitos y créditos): "
                f"{fmt_num(tm, 1)} UVT = {fmt_cop(uvt * tm)}. La app avisa si compras + ventas lo superan.")
        except (ValueError, KeyError):
            self.var_tope_movs.set("")

    # ------------------------------------------------------------ acciones
    def _poner_parametros(self, p: Parametros):
        for f in fields(Parametros):
            v = getattr(p, f.name)
            self.vars_param[f.name].set(v if isinstance(v, bool) else num_a_texto(v))

    def restablecer_parametros(self):
        """Vuelve a los valores por defecto de la sección 6 del informe."""
        self._poner_parametros(Parametros())
        self.var_preset.set(PRESET_DEFECTO)
        self.var_preset_desc.set(PRESETS[PRESET_DEFECTO][1])
        self.perfil_activo, self.estados_activos = None, {}
        self.var_cuenta.set(CUENTA_MANUAL)
        self._pintar_estados()
        self._estado("Configuración restablecida a los valores del informe.")

    def aplicar_preset(self):
        """Aplica el perfil elegido sobre los valores por defecto.

        El perfil Davivienda + Daviplata además fija la cuenta de origen (Daviplata, 65 UVT),
        los estados de confianza de su informe y Daviplata como método P2P.
        """
        nombre = self.var_preset.get()
        cambios, descripcion = PRESETS[nombre]
        self._poner_parametros(Parametros(**cambios))
        self.var_preset_desc.set(descripcion)
        if nombre == PERFIL_DAVI:
            self.perfil_activo = nombre
            self.var_cuenta.set(motor.CUENTA_DAVIPLATA)
            self.estados_activos = motor.estados_perfil_davivienda(motor.CUENTA_DAVIPLATA)
            self.var_p2p_metodo.set(motor.METODO_P2P_PERFIL_DAVIVIENDA)
            extra = f" Método P2P: {motor.METODO_P2P_PERFIL_DAVIVIENDA}."
        else:
            self.perfil_activo, self.estados_activos = None, {}
            self.var_cuenta.set(CUENTA_MANUAL)
            extra = ""
        self._pintar_estados()
        self._estado(f"Perfil aplicado: {nombre}.{extra} Pulse «Calcular» para ver el efecto.")

    def aplicar_cuenta(self):
        """Ajusta el cupo libre de 4x1000 según la cuenta desde la que sale el dinero."""
        cuenta = self.var_cuenta.get()
        if cuenta not in motor.CUENTAS_GMF:
            return
        self.vars_param["gmf_exento_uvt"].set(num_a_texto(motor.CUENTAS_GMF[cuenta]))
        if self.perfil_activo == PERFIL_DAVI:
            self.estados_activos = motor.estados_perfil_davivienda(cuenta)
            self._pintar_estados()
        try:
            uvt = leer_numero(self.vars_param["uvt"].get(), "UVT")
            cupo = fmt_cop(motor.cupo_exento_cuenta(cuenta, uvt))
        except ValueError:
            cupo = "?"
        self._estado(f"Cuenta que paga: {cuenta}. Cupo mensual libre de 4x1000: {cupo}.")

    def leer_parametros(self) -> Parametros:
        """Lee y valida la configuración. Lanza ``ValueError`` con todos los errores."""
        kw, errores = {}, []
        for f in fields(Parametros):
            var = self.vars_param[f.name]
            if isinstance(var, tk.BooleanVar):
                kw[f.name] = bool(var.get())
                continue
            try:
                kw[f.name] = leer_numero(var.get(), etiqueta(f.name))
            except ValueError as e:
                errores.append(str(e))
        if errores:
            raise ValueError("\n".join(errores))
        p = Parametros(**kw)
        errores = p.validar()
        if errores:
            raise ValueError("\n".join(errores))
        return p

    def colores_estado(self, nombre: str) -> str:
        """Color actual del estado de un parámetro (para la prueba automática)."""
        return str(self.lbl_estado[nombre].cget("foreground"))
