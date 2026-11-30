"""Pestaña «1 · Mi configuración»: perfil rápido, cuenta de origen y parámetros agrupados."""

from __future__ import annotations

from dataclasses import fields
import tkinter as tk
from tkinter import messagebox, ttk

from .. import motor
from ..motor import (ESTADOS_CON_ADVERTENCIA, PARAM_INFO, Operacion, Parametros, fmt_cop, fmt_num,
                     fmt_pct)
from .comun import (AMBAR, FONDO, FUENTE, ROJO, VERDE, Ayuda, MarcoDesplazable, icono_ayuda,
                    leer_numero, num_a_texto)
from .textos import (AYUDAS, CUENTA_MANUAL, GRUPOS, PERFIL_DAVI, PRESET_DEFECTO, PRESETS, UNIDADES,
                     estado_corto, etiqueta)

ANCHO_DOS_COLUMNAS = 1120
TEXTO_CHECK_RED = "Mover USDT por la blockchain (retiro o envío externo)"
#: Campos que «Seguir el mes» / «Empezar mes nuevo» actualizan.
CAMPOS_MES = ("gmf_acumulado_mes_cop", "retiros_hechos_mes", "movimientos_acumulado_mes_cop")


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
                  text="Define el cupo exento de 4x1000 (lo que puede sacar al mes sin pagarlo): Daviplata "
                       "65 UVT, Davivienda marcada como exenta 350 UVT, no marcada 0.").grid(
            row=1, column=2, sticky="w", pady=(8, 0))
        ttk.Button(rapido, text="↺ Volver a los valores del informe",
                   command=self.restablecer_parametros).grid(row=0, column=3, rowspan=2, padx=(10, 0))

        self.var_tope = tk.StringVar()
        self.var_tope_margen = tk.StringVar()
        self.var_tope_movs = tk.StringVar()
        self._mes_seguido = None  # resumen ya copiado con «Seguir el mes» (evita sumar dos veces)
        fila_cupo = ttk.Frame(tab)
        fila_cupo.pack(fill="x", pady=(2, 0))
        self.lbl_tope = tk.Label(fila_cupo, textvariable=self.var_tope, background=FONDO, foreground=VERDE,
                                 font=(FUENTE, 10, "bold"), anchor="w", justify="left")
        self.lbl_tope.pack(side="left")
        ttk.Button(fila_cupo, text="Empezar mes nuevo", command=self.empezar_mes_nuevo).pack(side="right")
        ttk.Button(fila_cupo, text="Seguir el mes con lo acumulado", command=self.seguir_mes).pack(
            side="right", padx=8)
        icono_ayuda(fila_cupo, "«Seguir el mes con lo acumulado» copia a «Dinero que ya salió este mes», "
                               "«Retiros que ya hizo» y «Movimientos que ya hizo» el estado final de la "
                               "última simulación (pide confirmación para no sumarlo dos veces). "
                               "«Empezar mes nuevo» los pone en 0.").pack(side="right")
        ttk.Label(tab, textvariable=self.var_tope_margen, style="Nota.TLabel", wraplength=1100,
                  justify="left").pack(anchor="w")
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
        self._entradas_param: dict[str, ttk.Entry] = {}
        self.var_red_info = tk.StringVar()
        defecto = Parametros()
        for titulo, descripcion, campos in GRUPOS:
            marco = ttk.LabelFrame(self._cont_grupos, text=titulo, padding=(10, 6, 10, 10))
            self._marcos_grupo.append(marco)
            ttk.Label(marco, text=descripcion, style="Nota.TLabel", wraplength=520,
                      justify="left").grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
            marco.columnconfigure(0, weight=1)
            for fila, nombre in enumerate(campos, start=1):
                self._fila_parametro(marco, fila, nombre, getattr(defecto, nombre))
            if "fijo_red_usdt" in campos:
                ttk.Label(marco, textvariable=self.var_red_info, style="Nota.TLabel").grid(
                    row=len(campos) + 1, column=0, columnspan=4, sticky="w")
        self._columnas_grupo = 0
        self._cont_grupos.bind("<Configure>", self._acomodar_grupos, add="+")
        self._acomodar_grupos()
        for nombre in ("usa_red_usdt", "fijo_red_usdt"):
            self.vars_param[nombre].trace_add("write", lambda *_a: self._actualizar_red())
        self._pintar_estados()
        self._actualizar_red()
        self._actualizar_tope()

    def _fila_parametro(self, marco, fila: int, nombre: str, valor):
        """Una fila: nombre + «?», campo, unidad y estado de confianza."""
        cel = ttk.Frame(marco)
        cel.grid(row=fila, column=0, columnspan=3 if nombre == "usa_red_usdt" else 1, sticky="w", pady=3)
        if nombre == "usa_red_usdt":
            var = tk.BooleanVar(value=valor)
            ttk.Checkbutton(cel, variable=var, text=TEXTO_CHECK_RED).pack(side="left")
        else:
            ttk.Label(cel, text=etiqueta(nombre)).pack(side="left")
        ayuda = icono_ayuda(cel, "")
        ayuda.pack(side="left", padx=(6, 0))
        self._ayuda_param[nombre] = ayuda.ayuda
        if nombre == "usa_red_usdt":
            pass
        elif isinstance(valor, bool):
            var = tk.BooleanVar(value=valor)
            ttk.Checkbutton(marco, variable=var, text="Sí").grid(row=fila, column=1, sticky="w", padx=8)
        else:
            var = tk.StringVar(value=num_a_texto(valor))
            entrada = ttk.Entry(marco, textvariable=var, width=12, justify="right")
            entrada.grid(row=fila, column=1, padx=4)
            self._entradas_param[nombre] = entrada
        var.trace_add("write", lambda *_a: self._actualizar_tope())
        self.vars_param[nombre] = var
        if nombre != "usa_red_usdt":  # su casilla ocupa las columnas del campo y la unidad
            ttk.Label(marco, text=UNIDADES.get(PARAM_INFO[nombre]["unidad"], PARAM_INFO[nombre]["unidad"]),
                      style="Nota.TLabel", width=12).grid(row=fila, column=2, sticky="w")
        self.lbl_estado[nombre] = tk.Label(marco, font=("Segoe UI", 9), anchor="w", width=19,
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

    def cupo_restante_config(self) -> float:
        """Cupo exento de 4x1000 que queda este mes según «Mi configuración» (lanza ``ValueError``)."""
        uvt = leer_numero(self.vars_param["uvt"].get(), "UVT")
        n = leer_numero(self.vars_param["gmf_exento_uvt"].get(), "Cupo exento")
        acum = leer_numero(self.vars_param["gmf_acumulado_mes_cop"].get(), "Dinero que ya salió")
        return max(0.0, uvt * n - acum)

    def _actualizar_red(self):
        """Gris/editable el costo de red según «Mover USDT por la blockchain» (aquí y en Mis operaciones)."""
        activo = bool(self.vars_param["usa_red_usdt"].get())
        entrada = self._entradas_param.get("fijo_red_usdt")
        if entrada is not None:
            entrada.state(["!disabled"] if activo else ["disabled"])
        if activo:
            try:
                red = leer_numero(self.vars_param["fijo_red_usdt"].get(), "Costo de red")
                texto = f"Retiro o envío por la blockchain: {fmt_num(red, 2)} USDT de red por operación."
            except ValueError:
                texto = "Retiro o envío por la blockchain: revise el costo de red."
        else:
            texto = "Operación interna: costo de red = 0."
        self.var_red_info.set(texto)
        if hasattr(self, "var_red_ops"):
            self._actualizar_red_ops()

    def _texto_margen_sin_cupo(self) -> str:
        """«Si el cupo se agota, necesita ~X % (≈ $Y por USDT…) de subida para no perder»."""
        try:
            p = self.leer_parametros()
        except ValueError:
            return ""
        if not (p.gmf_entrada_activo or p.gmf_salida_activo) or p.gmf_tasa <= 0:
            return "No tiene activo el 4x1000 en ningún débito: el cupo exento no cambia el resultado."
        precios, capitales = [], []
        for fila in getattr(self, "filas_op", []):
            try:
                op = Operacion(leer_numero(fila.compra.get(), "Compro a"), 1.0,
                               leer_numero(fila.monto.get(), "Monto"), fila.unidad.get() or "COP")
            except ValueError:
                continue
            if op.precio_compra > 0 and op.monto > 0:
                precios.append(op.precio_compra)
                capitales.append(op.capital_cop())
        if precios:
            precio = sum(precios) / len(precios)
            try:
                _, spread, pct = motor.margen_minimo_sin_cupo(p, precio, sum(capitales) / len(capitales))
                return (f"Si el cupo se agota, necesita ~{fmt_pct(pct, 2)} (≈ {fmt_cop(spread, 2)} por USDT con "
                        f"el precio medio de «Compro a» de sus filas, {fmt_num(precio, 0)} COP) de subida "
                        "para no perder.")
            except ValueError:
                pass
        return (f"Si el cupo se agota, necesita ~{fmt_pct(motor.margen_minimo_sin_cupo_simple(p), 2)} de "
                "subida para no perder (sin contar fijos, red ni slippage).")

    def _actualizar_tope(self):
        """Resume el cupo exento de 4x1000 (con color) y el tope de la billetera."""
        try:
            uvt = leer_numero(self.vars_param["uvt"].get(), "UVT")
            n = leer_numero(self.vars_param["gmf_exento_uvt"].get(), "Tope")
            acum = leer_numero(self.vars_param["gmf_acumulado_mes_cop"].get(), "Acumulado")
            tope = uvt * n
            if acum >= tope:
                color, estado = ROJO, "AGOTADO" if tope > 0 else "sin cupo"
            else:
                usado = acum / tope
                color = AMBAR if usado >= 0.8 else VERDE
                estado = f"usado {fmt_num(100 * usado, 0)} %"
            self.var_tope.set(f"Cupo exento de 4x1000: {fmt_num(n, 0)} UVT = {fmt_cop(tope)}  ·  {estado}"
                              f"  ·  le quedan {fmt_cop(max(0.0, tope - acum))} este mes")
            self.lbl_tope.configure(foreground=color)
        except ValueError:
            self.var_tope.set("Cupo exento de 4x1000: revise UVT, cupo y dinero ya movido.")
            self.lbl_tope.configure(foreground=AMBAR)
        self.var_tope_margen.set(self._texto_margen_sin_cupo())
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

    def seguir_mes(self) -> bool:
        """Copia el estado final de la última simulación al mes (cupo, retiros y movimientos)."""
        res, p = self.resumen, self.params_usados
        if not res or not p:
            if not self.smoke:
                messagebox.showinfo("Seguir el mes", "Primero pulse «Calcular».", parent=self)
            return False
        if self._mes_seguido is res:
            if not self.smoke:
                messagebox.showinfo("Seguir el mes", "Esta simulación ya se copió al mes. Cambie las filas por "
                                    "las nuevas operaciones y pulse «Calcular» antes de volver a hacerlo.",
                                    parent=self)
            return False
        n = len(self.resultados)
        valores = {"gmf_acumulado_mes_cop": res.acumulado_final,
                   "retiros_hechos_mes": p.retiros_hechos_mes + n,
                   "movimientos_acumulado_mes_cop": res.movimientos_final}
        mensaje = (f"Se copiará el estado final de la última simulación ({n} operaciones):\n\n"
                   f"• Dinero que ya salió este mes: {fmt_cop(valores['gmf_acumulado_mes_cop'])}\n"
                   f"• Retiros que ya hizo este mes: {fmt_num(valores['retiros_hechos_mes'], 0)}\n"
                   f"• Movimientos que ya hizo este mes: {fmt_cop(valores['movimientos_acumulado_mes_cop'])}\n\n"
                   "Esas operaciones quedan contadas en el mes: si vuelve a calcular las mismas filas, se "
                   "sumarían dos veces. Reemplácelas por las nuevas operaciones. ¿Continuar?")
        if not self.smoke and not messagebox.askyesno("Seguir el mes", mensaje, parent=self):
            return False
        for nombre, v in valores.items():
            self.vars_param[nombre].set(num_a_texto(round(v, 2)))
        self._mes_seguido = res
        self._estado(f"Mes actualizado con las {n} operaciones calculadas. Escriba las nuevas y pulse «Calcular».")
        return True

    def empezar_mes_nuevo(self):
        """Pone en 0 el dinero que ya salió, los retiros y los movimientos del mes."""
        for nombre in CAMPOS_MES:
            self.vars_param[nombre].set("0")
        self._mes_seguido = None
        self._estado("Mes nuevo: cupo exento de 4x1000, retiros y movimientos del mes en 0.")

    def aplicar_cuenta(self):
        """Ajusta el cupo exento de 4x1000 según la cuenta desde la que sale el dinero."""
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
        self._estado(f"Cuenta que paga: {cuenta}. Cupo mensual exento de 4x1000: {cupo}.")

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
