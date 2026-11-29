"""Gráficos propios dibujados sobre ``tkinter.Canvas`` (sin librerías externas).

Clases reutilizables:

- :class:`GraficoBase`: ejes, grilla, ticks "bonitos", leyenda, tooltips y
  redibujado automático al cambiar el tamaño.
- :class:`GraficoBarras`: barras positivas/negativas (verde/rojo) con línea de cero.
- :class:`GraficoLineas`: varias series con marcadores.
- :class:`GraficoApilado`: barras apiladas por categoría (composición de costos).
- :class:`GraficoCascada`: cascada (waterfall) de aportes hasta un total.

Cada clase recibe sus datos con ``set_datos(...)`` y se redibuja sola.
"""

from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Sequence

from .motor import fmt_compacto, fmt_cop, fmt_num

VERDE = "#2e9d5b"
ROJO = "#d1453b"
AMBAR = "#e0a21e"
AZUL = "#2f6db5"
GRIS = "#6b7280"
GRILLA = "#e5e7eb"
EJE = "#374151"
FONDO = "#ffffff"
PALETA = ("#2f6db5", "#e08a1e", "#7b4fc0", "#2e9d5b", "#d1453b", "#17a2b8", "#a0522d", "#6b7280")


def ticks_bonitos(vmin: float, vmax: float, n: int = 6) -> list[float]:
    """Ticks redondos (múltiplos de 1, 2, 2,5 o 5 x 10^k) que cubren [vmin, vmax]."""
    if not (math.isfinite(vmin) and math.isfinite(vmax)):
        return [0.0, 1.0]
    if vmin == vmax:
        delta = abs(vmin) * 0.05 or 1.0
        vmin, vmax = vmin - delta, vmax + delta
    paso_bruto = (vmax - vmin) / max(1, n - 1)
    mag = 10 ** math.floor(math.log10(paso_bruto))
    paso = mag * 10
    for mult in (1, 2, 2.5, 5, 10):
        if paso_bruto <= mult * mag:
            paso = mult * mag
            break
    ini = math.floor(vmin / paso) * paso
    fin = math.ceil(vmax / paso) * paso
    ticks = []
    v = ini
    while v <= fin + paso * 1e-9:
        ticks.append(round(v, 10))
        v += paso
    return ticks


class GraficoBase(tk.Canvas):
    """Lienzo con utilidades comunes. Las subclases implementan :meth:`dibujar`."""

    MARGEN_IZQ = 84
    MARGEN_DER = 20
    MARGEN_SUP = 62
    MARGEN_INF = 56

    def __init__(self, master, titulo: str = "", subtitulo: str = "",
                 formato_y: Callable[[float], str] = fmt_compacto, **kw):
        kw.setdefault("background", FONDO)
        kw.setdefault("highlightthickness", 0)
        super().__init__(master, **kw)
        self.titulo = titulo
        self.subtitulo = subtitulo
        self.formato_y = formato_y
        self._tips: dict[int, str] = {}
        self._pendiente = None
        self.f_titulo = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_normal = tkfont.Font(family="Segoe UI", size=9)
        self.f_peq = tkfont.Font(family="Segoe UI", size=8)
        self.bind("<Configure>", self._al_redimensionar)
        self.bind("<Motion>", self._al_mover)
        self.bind("<Leave>", lambda _e: self._ocultar_tip())

    # --- ciclo de dibujo ---------------------------------------------------
    def _al_redimensionar(self, _evento=None):
        """Agrupa eventos de cambio de tamaño y redibuja una sola vez."""
        if self._pendiente is not None:
            self.after_cancel(self._pendiente)
        self._pendiente = self.after(40, self.redibujar)

    def redibujar(self):
        """Borra todo y vuelve a dibujar con el tamaño actual."""
        self._pendiente = None
        self.delete("all")
        self._tips.clear()
        w, h = self.winfo_width(), self.winfo_height()
        if w < 120 or h < 120:
            return
        self._dibujar_titulo(w)
        self.dibujar(w, h)

    def dibujar(self, w: int, h: int):  # pragma: no cover - abstracto
        """Dibuja el contenido. Implementar en subclases."""
        raise NotImplementedError

    # --- utilidades ----------------------------------------------------------
    def area(self, w: int, h: int) -> tuple[int, int, int, int]:
        """Rectángulo de trazado (x0, y0, x1, y1)."""
        return (self.MARGEN_IZQ, self.MARGEN_SUP, w - self.MARGEN_DER, h - self.MARGEN_INF)

    def _dibujar_titulo(self, w):
        self.create_text(12, 10, text=self.titulo, anchor="nw", font=self.f_titulo, fill=EJE)
        if self.subtitulo:
            self.create_text(12, 30, text=self.subtitulo, anchor="nw", font=self.f_peq, fill=GRIS)

    def sin_datos(self, w, h, texto="Sin datos. Pulse «Analizar» en la pestaña Operaciones."):
        """Mensaje cuando no hay datos."""
        self.create_text(w / 2, h / 2, text=texto, font=self.f_normal, fill=GRIS)

    def eje_y(self, x0, y0, x1, y1, vmin, vmax) -> Callable[[float], float]:
        """Dibuja grilla horizontal y etiquetas del eje Y; devuelve la función valor->píxel."""
        ticks = ticks_bonitos(vmin, vmax)
        lo, hi = ticks[0], ticks[-1]

        def py(v: float) -> float:
            return y1 - (v - lo) / (hi - lo) * (y1 - y0)

        for t in ticks:
            y = py(t)
            self.create_line(x0, y, x1, y, fill=GRILLA)
            self.create_text(x0 - 6, y, text=self.formato_y(t), anchor="e", font=self.f_peq, fill=EJE)
        self.create_line(x0, y0, x0, y1, fill=EJE)
        self.create_line(x0, y1, x1, y1, fill=EJE)
        return py

    def etiquetas_x(self, centros: Sequence[float], etiquetas: Sequence[str], y1: float):
        """Etiquetas de categorías bajo el eje X (rotadas si no caben)."""
        if not centros:
            return
        ancho_disp = (centros[1] - centros[0]) if len(centros) > 1 else 200
        rotar = any(self.f_peq.measure(e) > ancho_disp - 4 for e in etiquetas)
        for cx, e in zip(centros, etiquetas):
            self.create_line(cx, y1, cx, y1 + 4, fill=EJE)
            if rotar:
                self.create_text(cx, y1 + 8, text=e, anchor="ne", angle=30, font=self.f_peq, fill=EJE)
            else:
                self.create_text(cx, y1 + 8, text=e, anchor="n", font=self.f_peq, fill=EJE)

    def leyenda(self, items: Sequence[tuple[str, str]], w: int, y: int = 46):
        """Leyenda horizontal (con salto de línea) alineada a la derecha."""
        x_der = w - self.MARGEN_DER
        filas, fila, ancho = [], [], 0
        max_ancho = w - self.MARGEN_IZQ - self.MARGEN_DER
        for texto, color in items:
            a = 18 + self.f_peq.measure(texto) + 14
            if fila and ancho + a > max_ancho:
                filas.append((fila, ancho))
                fila, ancho = [], 0
            fila.append((texto, color, a))
            ancho += a
        if fila:
            filas.append((fila, ancho))
        # si hay varias filas, se suben para no tapar el área de trazado
        y_ini = y - 14 * (len(filas) - 1)
        for i, (fila, ancho) in enumerate(filas):
            x = x_der - ancho
            yy = y_ini + i * 14
            for texto, color, a in fila:
                self.create_rectangle(x, yy - 5, x + 12, yy + 5, fill=color, outline="")
                self.create_text(x + 16, yy, text=texto, anchor="w", font=self.f_peq, fill=EJE)
                x += a

    def tip(self, item: int, texto: str):
        """Asocia un tooltip a un elemento del lienzo."""
        self._tips[item] = texto

    def _al_mover(self, e):
        cercanos = self.find_overlapping(e.x - 2, e.y - 2, e.x + 2, e.y + 2)
        for item in reversed(cercanos):
            if item in self._tips:
                self._mostrar_tip(e.x, e.y, self._tips[item])
                return
        self._ocultar_tip()

    def _mostrar_tip(self, x, y, texto):
        self.delete("tooltip")
        txt = self.create_text(x + 14, y + 14, text=texto, anchor="nw", font=self.f_normal,
                               fill="#111827", tags="tooltip", justify="left")
        bx0, by0, bx1, by1 = self.bbox(txt)
        w, h = self.winfo_width(), self.winfo_height()
        dx = (w - 4 - bx1) if bx1 > w - 4 else 0
        dy = (y - 14 - by1) if by1 > h - 4 else 0
        if dx or dy:
            self.move(txt, dx - (28 if dx else 0), dy)
            bx0, by0, bx1, by1 = self.bbox(txt)
        rect = self.create_rectangle(bx0 - 6, by0 - 4, bx1 + 6, by1 + 4, fill="#fffbe6",
                                     outline="#9ca3af", tags="tooltip")
        self.tag_lower(rect, txt)

    def _ocultar_tip(self):
        self.delete("tooltip")


class GraficoBarras(GraficoBase):
    """Barras verticales; verdes si el valor es >= 0 y rojas si es negativo."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.etiquetas: list[str] = []
        self.valores: list[float] = []
        self.tips_extra: list[str] = []
        self.resaltados: set[int] = set()

    def set_datos(self, etiquetas, valores, tips=None, resaltados=None):
        """Define categorías, valores, textos extra de tooltip y, opcionalmente,
        los índices que se pintan en ámbar (p. ej. operaciones en equilibrio)."""
        self.etiquetas, self.valores = list(etiquetas), list(valores)
        self.tips_extra = list(tips) if tips else [""] * len(self.valores)
        self.resaltados = set(resaltados or ())
        self.redibujar()

    def dibujar(self, w, h):
        if not self.valores:
            return self.sin_datos(w, h)
        x0, y0, x1, y1 = self.area(w, h)
        vmin, vmax = min(0, *self.valores), max(0, *self.valores)
        rango = (vmax - vmin) or 1
        py = self.eje_y(x0, y0 + 10, x1, y1, vmin - 0.08 * rango * (vmin < 0), vmax + 0.08 * rango)
        n = len(self.valores)
        paso = (x1 - x0) / n
        ancho = paso * 0.62
        centros = []
        for i, (v, et, extra) in enumerate(zip(self.valores, self.etiquetas, self.tips_extra)):
            cx = x0 + paso * (i + 0.5)
            centros.append(cx)
            color = AMBAR if i in self.resaltados else (VERDE if v >= 0 else ROJO)
            r = self.create_rectangle(cx - ancho / 2, py(0), cx + ancho / 2, py(v), fill=color, outline="")
            self.tip(r, f"{et}\nNeto: {_cop(v, True)}" + (f"\n{extra}" if extra else ""))
            ty, anc = (py(v) - 3, "s") if v >= 0 else (py(v) + 3, "n")
            self.create_text(cx, ty, text=fmt_compacto(v), anchor=anc, font=self.f_peq, fill=EJE)
        self.create_line(x0, py(0), x1, py(0), fill="#111827", width=2)
        self.etiquetas_x(centros, self.etiquetas, y1)
        items = [("Gana (neto >= 0)", VERDE), ("Pierde (neto < 0)", ROJO)]
        if self.resaltados:
            items.append(("Equilibrio", AMBAR))
        self.leyenda(items, w)


class GraficoLineas(GraficoBase):
    """Varias series sobre categorías comunes, con marcadores y tooltips."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.etiquetas: list[str] = []
        self.series: list[tuple[str, list[float], str, tuple]] = []

    def set_datos(self, etiquetas, series):
        """``series`` = [(nombre, valores, color, dash)] con dash = () para línea continua."""
        self.etiquetas = list(etiquetas)
        self.series = [(n, list(v), c, d) for n, v, c, d in series]
        self.redibujar()

    def dibujar(self, w, h):
        if not self.series or not self.etiquetas:
            return self.sin_datos(w, h)
        x0, y0, x1, y1 = self.area(w, h)
        todos = [v for _, vals, _, _ in self.series for v in vals]
        vmin, vmax = min(todos), max(todos)
        pad = (vmax - vmin) * 0.06 or 5
        py = self.eje_y(x0, y0 + 10, x1, y1, vmin - pad, vmax + pad)
        n = len(self.etiquetas)
        paso = (x1 - x0) / n
        centros = [x0 + paso * (i + 0.5) for i in range(n)]
        for nombre, vals, color, dash in self.series:
            pts = [c for i, v in enumerate(vals) for c in (centros[i], py(v))]
            if len(pts) >= 4:
                self.create_line(*pts, fill=color, width=2, dash=dash)
            for i, v in enumerate(vals):
                cx, cy = centros[i], py(v)
                m = self.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill=color, outline=FONDO)
                self.tip(m, f"{self.etiquetas[i]}\n{nombre}: {fmt_num(v, 2)} COP/USDT")
        self.etiquetas_x(centros, self.etiquetas, y1)
        self.leyenda([(n, c) for n, _, c, _ in self.series], w)


class GraficoApilado(GraficoBase):
    """Barras apiladas: composición de componentes positivos por categoría."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.etiquetas: list[str] = []
        self.componentes: list[tuple[str, list[float], str]] = []

    def set_datos(self, etiquetas, componentes):
        """``componentes`` = [(nombre, valores_por_categoría, color)]."""
        self.etiquetas = list(etiquetas)
        self.componentes = [(n, list(v), c) for n, v, c in componentes
                            if any(abs(x) > 1e-9 for x in v)]
        self.redibujar()

    def dibujar(self, w, h):
        if not self.componentes:
            return self.sin_datos(w, h)
        x0, y0, x1, y1 = self.area(w, h)
        n = len(self.etiquetas)
        totales = [sum(max(0.0, c[1][i]) for c in self.componentes) for i in range(n)]
        py = self.eje_y(x0, y0 + 10, x1, y1, 0, max(totales) * 1.1 or 1)
        paso = (x1 - x0) / n
        ancho = paso * 0.62
        centros = []
        for i in range(n):
            cx = x0 + paso * (i + 0.5)
            centros.append(cx)
            base = 0.0
            for nombre, vals, color in self.componentes:
                v = max(0.0, vals[i])
                if v <= 0:
                    continue
                r = self.create_rectangle(cx - ancho / 2, py(base + v), cx + ancho / 2, py(base),
                                          fill=color, outline=FONDO)
                pct = 100 * v / totales[i] if totales[i] else 0
                self.tip(r, f"{self.etiquetas[i]}\n{nombre}: {_cop(v)} ({fmt_num(pct, 1)} %)\n"
                            f"Total costos: {_cop(totales[i])}")
                base += v
            self.create_text(cx, py(base) - 3, text=fmt_compacto(base), anchor="s",
                             font=self.f_peq, fill=EJE)
        self.etiquetas_x(centros, self.etiquetas, y1)
        self.leyenda([(n, c) for n, _, c in self.componentes], w)


class GraficoCascada(GraficoBase):
    """Cascada: cada paso suma o resta desde el acumulado; termina en una barra total."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.pasos: list[tuple[str, float]] = []
        self.nombre_total = "Total"

    def set_datos(self, pasos, nombre_total="Neto total"):
        """``pasos`` = [(nombre, valor con signo)]."""
        self.pasos = [(n, v) for n, v in pasos]
        self.nombre_total = nombre_total
        self.redibujar()

    def dibujar(self, w, h):
        if not self.pasos:
            return self.sin_datos(w, h)
        x0, y0, x1, y1 = self.area(w, h)
        acumulados = [0.0]
        for _, v in self.pasos:
            acumulados.append(acumulados[-1] + v)
        total = acumulados[-1]
        vmin, vmax = min(0, *acumulados), max(0, *acumulados)
        rango = (vmax - vmin) or 1
        py = self.eje_y(x0, y0 + 10, x1, y1, vmin - 0.05 * rango * (vmin < 0), vmax + 0.08 * rango)
        n = len(self.pasos) + 1
        paso = (x1 - x0) / n
        ancho = paso * 0.62
        centros, etiquetas = [], []
        for i, (nombre, v) in enumerate(self.pasos):
            cx = x0 + paso * (i + 0.5)
            centros.append(cx)
            etiquetas.append(nombre)
            a, b = acumulados[i], acumulados[i + 1]
            color = VERDE if v >= 0 else ROJO
            r = self.create_rectangle(cx - ancho / 2, py(a), cx + ancho / 2, py(b), fill=color, outline="")
            self.tip(r, f"{nombre}: {_cop(v, True)}\nAcumulado: {_cop(b, True)}")
            self.create_text(cx, py(max(a, b)) - 3, text=fmt_compacto(v), anchor="s",
                             font=self.f_peq, fill=EJE)
            # conector con la siguiente barra
            self.create_line(cx + ancho / 2, py(b), cx + paso - ancho / 2, py(b), fill=GRIS, dash=(2, 2))
        cx = x0 + paso * (n - 0.5)
        centros.append(cx)
        etiquetas.append(self.nombre_total)
        r = self.create_rectangle(cx - ancho / 2, py(0), cx + ancho / 2, py(total),
                                  fill=AZUL, outline="")
        self.tip(r, f"{self.nombre_total}: {_cop(total, True)}")
        self.create_text(cx, py(max(0, total)) - 3, text=fmt_compacto(total), anchor="s",
                         font=self.f_peq, fill=EJE)
        self.create_line(x0, py(0), x1, py(0), fill="#111827", width=2)
        self.etiquetas_x(centros, etiquetas, y1)
        self.leyenda([("Aporte positivo", VERDE), ("Costo / pérdida", ROJO), (self.nombre_total, AZUL)], w)


def _cop(v: float, signo: bool = False) -> str:
    """Pesos con separador de miles, para tooltips."""
    return fmt_cop(v, 0, signo)
