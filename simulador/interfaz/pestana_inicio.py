"""Pestañas «Inicio» (bienvenida, pasos y resumen) y «Ayuda» (cómo usarlo y glosario)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .comun import ACENTO, BLANCO, FUENTE, escribir, texto_lectura
from .textos import AVISO_EDUCATIVO, AVISO_P2P, GLOSARIO

PASOS = (
    ("1", "Mi configuración", "Elija cómo opera (Binance P2P, spot, Davivienda…) y desde qué cuenta paga. "
                              "Así la app sabe qué comisiones y 4x1000 descontar.", "tab_parametros"),
    ("2", "Precios del mercado", "Opcional: consulte a cuánto está el USDT ahora o los anuncios P2P reales "
                                 "y cópielos a sus operaciones.", "tab_precio"),
    ("3", "Mis operaciones", "Escriba a qué precio compra, a qué precio vende y cuánto. Ya hay 10 "
                             "operaciones de ejemplo cargadas.", "tab_operaciones"),
    ("4", "Resultados y gráficos", "Pulse «Calcular» y vea cuánto gana o pierde cada operación, qué costo "
                                   "pesa más y el precio mínimo para no perder.", "tab_analisis"),
)


class InicioMixin:
    """Bienvenida con los pasos de uso y el resumen del último cálculo."""

    def _tab_inicio(self):
        tab = ttk.Frame(self.nb, padding=(18, 14))
        self.nb.add(tab, text="Inicio")
        self.tab_inicio = tab
        ttk.Label(tab, text="¿Le conviene comprar USDT y venderlos después?", style="Titulo.TLabel").pack(
            anchor="w")
        ttk.Label(tab, style="Subtitulo.TLabel", wraplength=1150, justify="left", text=(
            "Este simulador calcula cuánto le queda de verdad al comprar USDT con pesos y venderlos más tarde, "
            "descontando comisiones, el 4x1000, la red y la diferencia entre el precio anunciado y el real. "
            "También le dice a qué precio mínimo debe vender para no perder.")).pack(anchor="w", pady=(2, 12))

        pasos = ttk.Frame(tab)
        pasos.pack(fill="x")
        self._bandas_inicio(tab, antes_de=pasos)   # radar y comisiones: solo aparecen si hay novedades
        for c in range(len(PASOS)):
            pasos.columnconfigure(c, weight=1, uniform="pasos")
        for c, (numero, titulo, texto, destino) in enumerate(PASOS):
            tarjeta = ttk.Frame(pasos, style="Tarjeta.TFrame", padding=(14, 12))
            tarjeta.grid(row=0, column=c, sticky="nsew", padx=(0 if c == 0 else 10, 0))
            tk.Label(tarjeta, text=numero, font=(FUENTE, 14, "bold"), foreground=BLANCO, background=ACENTO,
                     width=2).pack(anchor="w")
            ttk.Label(tarjeta, text=titulo, style="TarjetaTitulo.TLabel").pack(anchor="w", pady=(8, 2))
            ttk.Label(tarjeta, text=texto, style="TarjetaNota.TLabel", wraplength=240, justify="left").pack(
                anchor="w", fill="x", expand=True)
            ttk.Button(tarjeta, text="Ir →", style="Enlace.TButton",
                       command=lambda d=destino: self.nb.select(getattr(self, d))).pack(anchor="e", pady=(8, 0))

        cab = ttk.Frame(tab)
        cab.pack(fill="x", pady=(18, 6))
        ttk.Label(cab, text="Resumen del último cálculo", style="Seccion.TLabel").pack(side="left")
        ttk.Button(cab, text="Ver todos los resultados →", style="Enlace.TButton",
                   command=lambda: self.nb.select(self.tab_analisis)).pack(side="right")
        self.fila_kpi_inicio = self._tarjetas_resumen(tab)
        self.fila_kpi_inicio.pack(fill="x")
        self.var_inicio_origen = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.var_inicio_origen, style="Nota.TLabel").pack(anchor="w", pady=(6, 0))

        ttk.Label(tab, text="⚠ " + AVISO_EDUCATIVO + " " + AVISO_P2P, style="Adv.TLabel", wraplength=1150,
                  justify="left").pack(anchor="w", side="bottom", fill="x")

    def _actualizar_inicio(self):
        self._llenar_tarjetas(self.fila_kpi_inicio.tarjetas)
        self.var_inicio_origen.set(
            f"Calculado con el perfil «{self.var_preset.get()}» y las {len(self.resultados)} operaciones de "
            "«Mis operaciones». Cambie cualquier dato y pulse «Calcular» para actualizar.")


class AyudaMixin:
    """Explicación de uso, colores y glosario."""

    def _tab_ayuda(self):
        tab = ttk.Frame(self.nb, padding=(14, 12))
        self.nb.add(tab, text="? Ayuda")
        self.tab_ayuda = tab
        ttk.Label(tab, text="Ayuda y glosario", style="Seccion.TLabel").pack(anchor="w")
        self.txt_ayuda = texto_lectura(tab, alto=20)
        self.txt_ayuda.tag_configure("termino", font=(FUENTE, 10, "bold"), spacing1=6)
        self.txt_ayuda.tag_configure("def", lmargin1=16, lmargin2=16, foreground="#374151")
        self.txt_ayuda.pack(fill="both", expand=True, pady=(6, 0))
        partes = [("Cómo usarlo en 4 pasos\n", ("h1",))]
        for numero, titulo, texto, _ in PASOS:
            partes.append((f"{numero}. {titulo}: ", ("termino",)))
            partes.append((texto + "\n", ()))
        partes += [
            ("Qué significan los colores\n", ("h1",)),
            ("Verde", ("gana",)), (": la operación deja ganancia.   ", ()),
            ("Rojo", ("pierde",)), (": deja pérdida.   ", ()),
            ("Ámbar", ("adv",)), (": queda casi igual, o es un aviso que conviene revisar.\n", ()),
            ("El símbolo ⚠ junto a un dato de la configuración indica que es estimado o no está verificado; "
             "pase el mouse sobre «?» para ver de dónde sale.\n", ()),
            ("Atajos\n", ("h1",)),
            ("F5 = Calcular. Los números se escriben como en Colombia (3.463,5) o con punto decimal (3463.5).\n", ()),
            ("Glosario\n", ("h1",)),
        ]
        for termino, definicion in GLOSARIO:
            partes.append((termino + "\n", ("termino",)))
            partes.append((definicion + "\n", ("def",)))
        partes.append(("\n" + AVISO_EDUCATIVO, ("nota",)))
        escribir(self.txt_ayuda, partes)

