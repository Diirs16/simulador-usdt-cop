"""Pestaña «2 · Precios del mercado»: referencia (Binance spot, TRM) y anuncios P2P reales."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

from .. import api, binance_privado, motor
from ..motor import Operacion, fmt_cop, fmt_num, fmt_pct
from .comun import (ROJO, Tarjeta, escribir, icono_ayuda, leer_numero, num_a_texto,
                    parsear_filas, texto_lectura)
from .textos import AVISO_P2P


class MercadoMixin:
    """Consulta de precios en hilos (la ventana no se congela) y copia a las operaciones."""

    def _tab_mercado(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="2 · Precios del mercado")
        self.tab_precio = tab
        ttk.Label(tab, text="¿A cuánto está el USDT ahora?", style="Seccion.TLabel").pack(anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", text=(
            "Paso opcional. Consulte el precio de referencia o los anuncios P2P reales y, si quiere, "
            "cópielos a sus operaciones. Sin internet puede escribir los precios a mano.")).pack(anchor="w")
        self.nb_mercado = ttk.Notebook(tab)
        self.nb_mercado.pack(fill="both", expand=True, pady=(8, 0))
        self._sub_referencia()
        self._sub_p2p()

    # ======================================================== Referencia
    def _sub_referencia(self):
        tab = ttk.Frame(self.nb_mercado, padding=12)
        self.nb_mercado.add(tab, text="Precio de referencia (Binance / TRM)")
        self.precios: dict[str, api.Cotizacion] = {}
        self._consultando = False

        barra = ttk.Frame(tab)
        barra.pack(fill="x")
        self.btn_consultar = ttk.Button(barra, text="Consultar precios ahora", style="Accion.TButton",
                                        command=self.consultar_precios)
        self.btn_consultar.pack(side="left")
        self.var_estado_precio = tk.StringVar(
            value="Sin consultar. Usa fuentes públicas sin clave. Sin internet: escriba los precios abajo.")
        ttk.Label(barra, textvariable=self.var_estado_precio, style="Nota.TLabel").pack(side="left", padx=12)

        # Credenciales de Binance (opcional, solo lectura). Al abrir solo se mira si existe el
        # archivo cifrado: no se descifra ni se usa la red hasta pulsar «Verificar clave».
        barra_cred = ttk.Frame(tab)
        barra_cred.pack(fill="x", pady=(6, 0))
        self._verificando_cred = False
        self.btn_verificar_cred = ttk.Button(barra_cred, text="Verificar clave",
                                             command=self.verificar_credenciales)
        self.btn_verificar_cred.pack(side="left")
        self._probando_cred = False
        self.btn_probar_cred = ttk.Button(barra_cred, text="Probar credenciales",
                                          command=self.probar_credenciales)
        self.btn_probar_cred.pack(side="left", padx=(6, 0))
        self.var_estado_cred = tk.StringVar(value=binance_privado.estado_local().texto)
        ttk.Label(barra_cred, textvariable=self.var_estado_cred, style="Nota.TLabel",
                  wraplength=1000, justify="left").pack(side="left", padx=12)

        tarjetas = ttk.Frame(tab)
        tarjetas.pack(fill="x", pady=10)
        for c in range(3):
            tarjetas.columnconfigure(c, weight=1, uniform="t")
        self.tj_ask = Tarjeta(tarjetas, "Comprar 1 USDT le cuesta (ask)",
                              "El precio más bajo al que alguien le vende USDT ahora mismo (Binance spot).")
        self.tj_bid = Tarjeta(tarjetas, "Vender 1 USDT le paga (bid)",
                              "El precio más alto que alguien le paga por un USDT ahora mismo (Binance spot).")
        self.tj_trm = Tarjeta(tarjetas, "Dólar oficial (TRM)",
                              "Tasa oficial del día; es un promedio del día hábil anterior, solo referencia.")
        for c, tj in enumerate((self.tj_ask, self.tj_bid, self.tj_trm)):
            tj.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 6, 0))

        manual = ttk.LabelFrame(tab, text="Precios usados para el cálculo (puede escribirlos a mano)",
                                padding=10)
        manual.pack(fill="x")
        self.var_bid = tk.StringVar()
        self.var_ask = tk.StringVar()
        self.var_trm = tk.StringVar()
        self.var_capital_ref = tk.StringVar(value="5.000.000")
        for i, (t, var) in enumerate((("Compra (ask)", self.var_ask), ("Venta (bid)", self.var_bid),
                                      ("TRM (opcional)", self.var_trm),
                                      ("Monto de prueba (COP)", self.var_capital_ref))):
            ttk.Label(manual, text=t).grid(row=0, column=2 * i, sticky="e", padx=(12 if i else 0, 4))
            ttk.Entry(manual, textvariable=var, width=12, justify="right").grid(row=0, column=2 * i + 1)
        ttk.Button(manual, text="Calcular", command=self.calcular_diferencias).grid(row=0, column=8, padx=12)

        ttk.Label(tab, text="¿Qué pasa si compro ahora y vendo de inmediato?", style="Negrita.TLabel").pack(
            anchor="w", pady=(10, 2))
        self.txt_precio = texto_lectura(tab, alto=8)
        self.txt_precio.pack(fill="both", expand=True)
        escribir(self.txt_precio, "Pulse «Consultar precios ahora» o escriba compra y venta y pulse «Calcular».")

        ttk.Label(tab, text="Detalle por fuente", style="Negrita.TLabel").pack(anchor="w", pady=(10, 2))
        cols = ("fuente", "valor", "bid", "ask", "detalle")
        self.tree_precios = ttk.Treeview(tab, columns=cols, show="headings", height=6)
        for c, t, w, a in (("fuente", "Fuente", 220, "w"), ("valor", "Valor (COP)", 110, "e"),
                           ("bid", "Venta (bid)", 100, "e"), ("ask", "Compra (ask)", 100, "e"),
                           ("detalle", "Detalle", 520, "w")):
            self.tree_precios.heading(c, text=t)
            self.tree_precios.column(c, width=w, anchor=a, stretch=(c == "detalle"))
        self.tree_precios.tag_configure("error", foreground=ROJO)
        self.tree_precios.pack(fill="x")
        ttk.Label(tab, text="⚠ " + AVISO_P2P, style="Adv.TLabel", wraplength=1150, justify="left").pack(
            fill="x", pady=(8, 0))

    def consultar_precios(self):
        """Lanza la consulta en un hilo para no congelar la ventana."""
        if self._consultando:
            return
        self._consultando = True
        self.btn_consultar.state(["disabled"])
        self.var_estado_precio.set("Consultando fuentes públicas...")
        threading.Thread(target=lambda: self._cola.put(("precios", api.consultar_todo())), daemon=True).start()

    def verificar_credenciales(self, **kw):
        """Verifica permisos (solo lectura) y saldo USDT en un hilo. Nunca muestra la clave."""
        if self._verificando_cred:
            return
        self._verificando_cred = True
        self.btn_verificar_cred.state(["disabled"])
        self.var_estado_cred.set("Verificando la clave de Binance (permisos y saldo USDT)...")
        threading.Thread(target=lambda: self._cola.put(
            ("credenciales", binance_privado.verificar_configuracion(**kw))), daemon=True).start()

    def probar_credenciales(self, **kw):
        """Prueba paso a paso (descifrar, hora, permisos, lectura mínima) en un hilo aparte.

        Muestra tipo de clave, key enmascarada, ✓/✗ por paso, desfase y causa; nunca la firma,
        la query firmada, el PEM ni la respuesta de Binance."""
        if self._probando_cred:
            return
        self._probando_cred = True
        self.btn_probar_cred.state(["disabled"])
        self.var_estado_cred.set("Probando credenciales (descifrar → hora → permisos → lectura)...")
        threading.Thread(target=lambda: self._cola.put(
            ("prueba_cred", binance_privado.probar_credenciales(**kw))), daemon=True).start()

    def _mostrar_prueba_credenciales(self, res: binance_privado.ResultadoPrueba):
        self._probando_cred = False
        self.btn_probar_cred.state(["!disabled"])
        self.ultima_prueba_cred = res
        self.var_estado_cred.set(res.texto())
        self._estado("Credenciales: prueba correcta." if res.ok else
                     "Credenciales: la prueba encontró problemas (ver «2 · Precios del mercado»).")

    def _mostrar_credenciales(self, estado: binance_privado.EstadoCredenciales):
        self._verificando_cred = False
        self.btn_verificar_cred.state(["!disabled"])
        self.var_estado_cred.set(estado.texto)

    def _mostrar_precios(self, resultados: dict[str, api.Cotizacion]):
        """Llena la tabla de fuentes y precarga compra/venta/TRM si respondieron."""
        self._consultando = False
        self.btn_consultar.state(["!disabled"])
        self.precios = resultados
        self.tree_precios.delete(*self.tree_precios.get_children())
        for c in resultados.values():
            if c.ok:
                self.tree_precios.insert("", "end", values=(
                    c.fuente, fmt_num(c.valor, 2), fmt_num(c.bid, 2) if c.bid else "",
                    fmt_num(c.ask, 2) if c.ask else "", f"{c.detalle}  ({c.hora})".strip()))
            else:
                self.tree_precios.insert("", "end", tags=("error",),
                                         values=(c.fuente, "-", "", "", f"No respondió: {c.error}"))
        bid, ask, fuente = api.referencia_operable(resultados)
        trm = resultados.get("trm")
        if trm and trm.ok:
            self.var_trm.set(num_a_texto(round(trm.valor, 2)))
        n_ok = sum(c.ok for c in resultados.values())
        if bid is None:
            self.var_estado_precio.set(f"Sin conexión ({n_ok}/{len(resultados)} fuentes respondieron). "
                                       "MODO OFFLINE: escriba la compra y la venta a mano.")
            return
        self.var_bid.set(num_a_texto(round(bid, 2)))
        self.var_ask.set(num_a_texto(round(ask, 2)))
        self.var_estado_precio.set(f"Listo: {n_ok} de {len(resultados)} fuentes respondieron. "
                                   f"Referencia: {fuente}.")
        self.calcular_diferencias()

    def calcular_diferencias(self):
        """Explica en palabras qué pasaría al comprar al ask y vender de inmediato al bid."""
        try:
            bid = leer_numero(self.var_bid.get(), "Venta (bid)")
            ask = leer_numero(self.var_ask.get(), "Compra (ask)")
            capital = leer_numero(self.var_capital_ref.get(), "Monto de prueba")
            trm = leer_numero(self.var_trm.get(), "TRM") if self.var_trm.get().strip() else None
            p = self.leer_parametros()
            if bid <= 0 or ask <= 0 or capital <= 0:
                raise ValueError("Compra, venta y monto deben ser mayores que 0.")
            r = motor.analizar_operacion(Operacion(ask, bid, capital), p, p.gmf_acumulado_mes_cop)
        except ValueError as e:
            self._error("Revise los precios", str(e))
            return
        medio = (bid + ask) / 2
        self.tj_ask.poner(f"$ {fmt_num(ask, 2)}", "por cada USDT")
        self.tj_bid.poner(f"$ {fmt_num(bid, 2)}", f"diferencia con la compra: {fmt_num(ask - bid, 2)} COP")
        if trm:
            self.tj_trm.poner(f"$ {fmt_num(trm, 2)}", f"el USDT está {fmt_num(medio - trm, 2)} COP "
                                                     f"({fmt_pct((medio - trm) / trm, 2, True)}) frente a la TRM")
        else:
            self.tj_trm.poner("-", "sin dato")
        partes = []
        if ask < bid:
            partes.append(("⚠ La compra quedó por debajo de la venta: revise los valores.\n", ("adv",)))
        partes += [
            (f"Si compra {fmt_cop(capital)} al precio de compra y los vende enseguida, ", ()),
            (f"{'gana' if r.neto_cop > 0 else 'pierde'} {fmt_cop(abs(r.neto_cop))} "
             f"({fmt_pct(r.neto_pct, 3, True)})", ("gana" if r.neto_cop > 0 else "pierde",)),
            (f", porque paga {fmt_cop(r.costo_total)} en costos.\n", ()),
            ("Para no perder, tendría que vender a ", ()),
            (f"{fmt_num(r.ps_min, 2)} COP o más", ("h2",)),
            (f" ({fmt_num(r.spread_minimo, 2)} COP por encima del precio de compra).\n", ()),
            (f"Con su ganancia mínima de {fmt_num(p.margen_objetivo_pct, 2)} %: vender a "
             f"{fmt_num(r.ps_objetivo, 2)}. Con el colchón de seguridad de {fmt_num(p.colchon_cop, 0)} COP: "
             f"{fmt_num(r.ps_min + p.colchon_cop, 2)}.\n", ()),
            (f"Si quisiera vender ya al precio de venta actual, solo le convendría comprar a "
             f"{fmt_num(r.pb_max, 2)} COP o menos.\n", ()),
        ]
        otras = [(c.fuente, c.valor) for k, c in self.precios.items()
                 if c.ok and k not in ("binance_book", "trm") and c.valor]
        if otras:
            partes.append(("\nOtras referencias: " + "; ".join(
                f"{n} {fmt_num(v, 2)} ({'+' if medio - v > 0 else ''}{fmt_num(medio - v, 2)})"
                for n, v in otras) + ".\n", ("nota",)))
        partes.append(("\nComprar y vender en el mismo momento casi siempre pierde: se necesita que el "
                       "precio suba a su favor.", ("adv",)))
        escribir(self.txt_precio, partes)
        self._estado("Precios de referencia actualizados.")
        if self.p2p is not None:
            self._escribir_resumen_p2p()

    # ======================================================== P2P
    def _sub_p2p(self):
        tab = ttk.Frame(self.nb_mercado, padding=12)
        self.nb_mercado.add(tab, text="Anuncios P2P reales (Nequi, Daviplata…)")
        self.tab_p2p = tab
        self.p2p: api.ConsultaP2P | None = None
        self.p2p_resumen: api.ResumenP2P | None = None
        self._consultando_p2p = False

        filtros = ttk.Frame(tab, style="Tarjeta.TFrame", padding=(12, 8))
        filtros.pack(fill="x")
        self.var_p2p_metodo = tk.StringVar(value=api.METODO_DEFECTO)
        self.var_p2p_monto = tk.StringVar(value=num_a_texto(api.MONTO_DEFECTO_COP))
        self.var_p2p_fin = tk.StringVar(value="")
        self.var_p2p_merchant = tk.BooleanVar(value=False)
        ttk.Label(filtros, text="Pago con", style="Tarjeta.TLabel").pack(side="left")
        ttk.Combobox(filtros, textvariable=self.var_p2p_metodo, values=list(api.METODOS_PAGO),
                     state="readonly", width=12).pack(side="left", padx=(4, 14))
        ttk.Label(filtros, text="Monto (COP)", style="Tarjeta.TLabel").pack(side="left")
        ttk.Entry(filtros, textvariable=self.var_p2p_monto, width=11, justify="right").pack(
            side="left", padx=(4, 14))
        ttk.Label(filtros, text="Cumplimiento mín. %", style="Tarjeta.TLabel").pack(side="left")
        ttk.Entry(filtros, textvariable=self.var_p2p_fin, width=5, justify="right").pack(side="left", padx=4)
        icono_ayuda(filtros, "Porcentaje de órdenes que el comerciante completó. Vacío = sin filtro.").pack(
            side="left", padx=(0, 14))
        ttk.Checkbutton(filtros, text="Solo comerciantes verificados", variable=self.var_p2p_merchant,
                        style="Tarjeta.TCheckbutton").pack(side="left")
        self.btn_p2p = ttk.Button(filtros, text="Buscar anuncios", style="Accion.TButton",
                                  command=self.consultar_p2p)
        self.btn_p2p.pack(side="right")

        self.var_estado_p2p = tk.StringVar(
            value=f"Sin consultar. Máximo una búsqueda cada {api.INTERVALO_MIN_P2P_S:.0f} segundos.")
        ttk.Label(tab, textvariable=self.var_estado_p2p, wraplength=1150, justify="left").pack(
            fill="x", pady=(8, 0))

        tablas = ttk.Frame(tab)
        tablas.pack(fill="both", expand=True, pady=6)
        tablas.columnconfigure(0, weight=1, uniform="p")
        tablas.columnconfigure(1, weight=1, uniform="p")
        tablas.rowconfigure(0, weight=1)
        self.tree_p2p = {}
        for col, (lado, titulo) in enumerate((
                ("compra", "Para COMPRAR USDT (le venden) · mejor = más barato"),
                ("venta", "Para VENDER USDT (le compran) · mejor = más caro"))):
            marco = ttk.LabelFrame(tablas, text=titulo, padding=4)
            marco.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
            cols = ("precio", "min", "max", "disp", "comerciante", "fin")
            tree = ttk.Treeview(marco, columns=cols, show="headings", height=8)
            for c, t, w, a in (("precio", "Precio", 75, "e"), ("min", "Mín. COP", 85, "e"),
                               ("max", "Máx. COP", 90, "e"), ("disp", "USDT", 75, "e"),
                               ("comerciante", "Comerciante", 130, "w"), ("fin", "Cumpl.", 60, "e")):
                tree.heading(c, text=t)
                tree.column(c, width=w, anchor=a, stretch=(c == "comerciante"))
            tree.tag_configure("error", foreground=ROJO)
            tree.pack(fill="both", expand=True)
            self.tree_p2p[lado] = tree

        self.txt_p2p = texto_lectura(tab, alto=7)
        self.txt_p2p.pack(fill="x", pady=4)
        escribir(self.txt_p2p, "Pulse «Buscar anuncios» para ver los mejores precios de compra y venta.")

        usar = ttk.LabelFrame(tab, text="Usar estos precios en mis operaciones", padding=(10, 6))
        usar.pack(fill="x")
        self.var_p2p_tipo = tk.StringVar(value="Mejor precio")
        self.var_p2p_destino = tk.StringVar(value="todas")
        self.var_p2p_filas = tk.StringVar(value="1-10")
        ttk.Label(usar, text="Precio").pack(side="left")
        ttk.Combobox(usar, textvariable=self.var_p2p_tipo, state="readonly", width=16,
                     values=("Mejor precio", f"Mediana top {api.N_MEDIANA}")).pack(side="left", padx=(4, 12))
        ttk.Radiobutton(usar, text="En todas mis operaciones", value="todas",
                        variable=self.var_p2p_destino).pack(side="left")
        ttk.Radiobutton(usar, text="Solo en las filas", value="filas",
                        variable=self.var_p2p_destino).pack(side="left", padx=(10, 2))
        ttk.Entry(usar, textvariable=self.var_p2p_filas, width=10).pack(side="left")
        icono_ayuda(usar, "Ejemplo: 1,3,5-7. Copia el precio de compra a «Compro a» y el de venta a "
                          "«Vendo a». Son precios de este momento, no garantizados.").pack(side="left", padx=4)
        self.btn_usar_p2p = ttk.Button(usar, text="Copiar a operaciones →", command=self.usar_p2p_en_operaciones)
        self.btn_usar_p2p.pack(side="right")
        self.btn_usar_p2p.state(["disabled"])
        ttk.Label(tab, style="Adv.TLabel", wraplength=1150, justify="left",
                  text="⚠ " + api.AVISO_ENDPOINT_P2P).pack(fill="x", pady=(6, 0))

    def _leer_filtros_p2p(self) -> tuple[str, float, float | None, bool]:
        """Lee método, monto, cumplimiento mínimo y «solo comerciantes». Lanza ``ValueError``."""
        metodo = self.var_p2p_metodo.get()
        if metodo not in api.METODOS_PAGO:
            raise ValueError(f"Método de pago desconocido: {metodo}")
        monto = leer_numero(self.var_p2p_monto.get(), "Monto P2P (COP)")
        if monto <= 0:
            raise ValueError("Monto P2P (COP): debe ser mayor que 0.")
        fin = None
        if self.var_p2p_fin.get().strip():
            fin = leer_numero(self.var_p2p_fin.get(), "Cumplimiento mínimo (%)")
            if not 0 <= fin <= 100:
                raise ValueError("Cumplimiento mínimo (%): debe estar entre 0 y 100.")
        return metodo, monto, fin, bool(self.var_p2p_merchant.get())

    def consultar_p2p(self, transporte=None, limitador=api.LIMITADOR_P2P):
        """Consulta Binance P2P en un hilo. ``transporte`` permite simular la red en las pruebas."""
        if self._consultando_p2p:
            return
        try:
            metodo, monto, fin, merchant = self._leer_filtros_p2p()
        except ValueError as e:
            self._error("Revise los filtros P2P", str(e))
            return
        self._consultando_p2p = True
        self.btn_p2p.state(["disabled"])
        self.var_estado_p2p.set(f"Buscando anuncios P2P con {metodo}...")

        def trabajo():
            try:
                res = api.consultar_p2p(metodo, monto, fin, merchant, transporte=transporte,
                                        limitador=limitador)
            except Exception as e:  # consultar_p2p no debería lanzar; defensa extra
                res = api.ConsultaP2P(metodo=metodo, monto_cop=monto, error=f"Error inesperado: {e}")
            self._cola.put(("p2p", res))

        threading.Thread(target=trabajo, daemon=True).start()

    def _spot_trm(self) -> tuple[float | None, float | None, float | None]:
        """Venta, compra y TRM de referencia (si son legibles); solo para comparar."""
        valores = []
        for var in (self.var_bid, self.var_ask, self.var_trm):
            try:
                v = leer_numero(var.get(), "ref") if var.get().strip() else None
            except ValueError:
                v = None
            valores.append(v if v and v > 0 else None)
        return tuple(valores)

    def _mostrar_p2p(self, consulta: api.ConsultaP2P):
        """Llena las tablas P2P y el resumen. Si falló, el modo manual sigue intacto."""
        self._consultando_p2p = False
        self.btn_p2p.state(["!disabled"])
        self.p2p = consulta
        for lado_nombre, tree in self.tree_p2p.items():
            tree.delete(*tree.get_children())
            lado = getattr(consulta, lado_nombre)
            if lado is None or not lado.anuncios:
                motivo = (lado.error if lado else "") or consulta.error or "sin anuncios"
                tree.insert("", "end", tags=("error",), values=("-", "", "", "", motivo, ""))
                continue
            for a in lado.anuncios:
                fin = fmt_pct(a.finalizacion, 1) if a.finalizacion is not None else "?"
                tree.insert("", "end", values=(
                    fmt_num(a.precio, 2), fmt_num(a.minimo_cop, 0),
                    fmt_num(a.maximo_cop, 0) if a.maximo_cop else "?",
                    fmt_num(a.disponible_usdt, 2), a.comerciante + (" ✓" if a.es_comerciante else ""), fin))
        self._escribir_resumen_p2p()
        if consulta.ok:
            n_c = len(consulta.compra.anuncios) if consulta.compra else 0
            n_v = len(consulta.venta.anuncios) if consulta.venta else 0
            ident = consulta.identificador or "todos los métodos"
            self.var_estado_p2p.set(
                f"Anuncios con {consulta.metodo} (identificador «{ident}») a las {consulta.hora}: {n_c} para "
                f"comprar y {n_v} para vender que aceptan {fmt_cop(consulta.monto_cop or 0)}.")
            self._estado("Anuncios P2P actualizados (precios del momento, no garantizados).")
        else:
            self.var_estado_p2p.set(f"P2P no disponible: {consulta.error}  Puede seguir con precios a mano.")
            self._estado("La búsqueda P2P falló; puede seguir con precios escritos a mano.")

    def _escribir_resumen_p2p(self):
        """Resume mejor precio, mediana, profundidad, spread y diferencias con la referencia."""
        c = self.p2p
        if c is None:
            return
        bid, ask, trm = self._spot_trm()
        compra = c.compra.anuncios if c.compra else []
        venta = c.venta.anuncios if c.venta else []
        r = self.p2p_resumen = api.calcular_resumen_p2p(compra, venta, bid, ask, trm)
        partes = [(f"Resumen P2P · {c.metodo} · monto {fmt_cop(c.monto_cop or 0)} · {c.hora}\n", ("h2",))]
        for nombre, rl in (("Comprar USDT", r.compra), ("Vender USDT", r.venta)):
            if rl is None:
                partes.append((f"{nombre}: no hay anuncios que sirvan.\n", ("adv",)))
                continue
            partes.append((f"{nombre}: mejor {fmt_num(rl.mejor, 2)} · mediana de los {rl.n_mediana} "
                           f"mejores {fmt_num(rl.mediana, 2)} · disponible {fmt_num(rl.profundidad_usdt, 2)} "
                           f"USDT ≈ {fmt_cop(rl.profundidad_cop)} en {rl.n} anuncios\n", ()))
        if r.spread_cop is not None:
            partes.append(("Si compra y vende ya mismo (mejor venta − mejor compra): ", ()))
            partes.append((f"{fmt_num(r.spread_cop, 2)} COP por USDT ({fmt_pct(r.spread_pct, 3, True)})",
                           ("gana" if r.spread_cop > 0 else "pierde",)))
            partes.append((f"; con medianas {fmt_num(r.spread_mediana_cop, 2)} COP\n", ()))
            if r.spread_cop <= 0:
                partes.append(("Comprar y vender ahora en P2P pierde, incluso antes del 4x1000 y demás "
                               "costos.\n", ("adv",)))
            else:
                partes.append(("⚠ Diferencia positiva: suele ser un anuncio pequeño o desactualizado; revise "
                               "montos y comerciante.\n", ("adv",)))
        for concepto, dif, frac in r.comparaciones:
            partes.append((f"{concepto}: {'+' if dif > 0 else ''}{fmt_num(dif, 2)} COP "
                           f"({fmt_pct(frac, 3, True)})\n", ("nota",)))
        if not r.comparaciones:
            partes.append(("Para comparar con Binance spot y la TRM, consulte la pestaña «Precio de "
                           "referencia».\n", ("nota",)))
        for aviso in c.avisos:
            partes.append((f"⚠ {aviso}\n", ("adv",)))
        escribir(self.txt_p2p, partes)
        listo = r.compra is not None and r.venta is not None
        self.btn_usar_p2p.state(["!disabled"] if listo else ["disabled"])

    def usar_p2p_en_operaciones(self) -> list[int] | None:
        """Copia los precios P2P (compra y venta) a las operaciones elegidas. Devuelve las filas (base 0)."""
        r = self.p2p_resumen
        if r is None or r.compra is None or r.venta is None:
            self._error("Sin precios P2P", "Primero pulse «Buscar anuncios» y obtenga anuncios de compra y venta.")
            return None
        mediana = self.var_p2p_tipo.get().startswith("Mediana")
        pc = r.compra.mediana if mediana else r.compra.mejor
        pv = r.venta.mediana if mediana else r.venta.mejor
        try:
            if self.var_p2p_destino.get() == "todas":
                # Solo las filas que el usuario usa (con monto); si ninguna lo tiene, todas.
                filas = [i for i, f in enumerate(self.filas_op) if f.monto.get().strip()] \
                    or list(range(self.N_OPERACIONES))
            else:
                filas = parsear_filas(self.var_p2p_filas.get(), self.N_OPERACIONES)
        except ValueError as e:
            self._error("Filas inválidas", str(e))
            return None
        for i in filas:
            self.filas_op[i].compra.set(num_a_texto(round(pc, 2)))
            self.filas_op[i].venta.set(num_a_texto(round(pv, 2)))
        self._limpiar_resultados_ops()
        texto_filas = ", ".join(str(i + 1) for i in filas)
        self.var_origen_precios.set(
            f"⚠ Filas {texto_filas}: precios P2P COTIZADOS a las {self.p2p.hora} ({self.p2p.metodo}, "
            f"{self.var_p2p_tipo.get().lower()}): compra {fmt_num(pc, 2)} / venta {fmt_num(pv, 2)}. "
            "No están garantizados: el precio real depende del comerciante y del momento de la orden.")
        self._estado(f"Precios P2P copiados a las operaciones {texto_filas}. Pulse «Calcular».")
        if not self.smoke:
            self.nb.select(self.tab_operaciones)
        return filas

