"""Piezas compartidas de la interfaz: colores, estilos, números, ayudas emergentes y tarjetas."""

from __future__ import annotations

import math
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from ..motor import fmt_num

# ---------------------------------------------------------------------------
# Paleta
# ---------------------------------------------------------------------------

FONDO = "#f3f4f6"          # fondo de la ventana
BLANCO = "#ffffff"         # tarjetas y tablas
BORDE = "#e5e7eb"
TEXTO = "#111827"
GRIS = "#6b7280"
ACENTO = "#2563eb"         # botón principal
ACENTO_OSCURO = "#1d4ed8"
VERDE = "#15803d"
ROJO = "#b91c1c"
AMBAR = "#b45309"
COLOR_ADV = AMBAR
FONDO_ADV = "#fef3c7"      # banda de aviso
FONDO_TIP = "#fffbe6"
COLOR_VEREDICTO = {"GANA": VERDE, "PIERDE": ROJO, "EQUILIBRIO": AMBAR}
TEXTO_VEREDICTO = {"GANA": "Gana", "PIERDE": "Pierde", "EQUILIBRIO": "Queda igual"}

FUENTE = "Segoe UI"


def configurar_estilos(raiz: tk.Tk) -> None:
    """Tema claro y uniforme (``clam``) con botón principal azul y tarjetas blancas."""
    st = ttk.Style(raiz)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    raiz.configure(background=FONDO)
    for nombre in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        tkfont.nametofont(nombre).configure(family=FUENTE, size=10)
    st.configure(".", background=FONDO, foreground=TEXTO, font=(FUENTE, 10))
    st.configure("TFrame", background=FONDO)
    st.configure("Tarjeta.TFrame", background=BLANCO, relief="solid", borderwidth=1)
    st.configure("TLabel", background=FONDO, foreground=TEXTO)
    st.configure("Titulo.TLabel", font=(FUENTE, 16, "bold"))
    st.configure("Subtitulo.TLabel", font=(FUENTE, 10), foreground=GRIS)
    st.configure("Seccion.TLabel", font=(FUENTE, 12, "bold"))
    st.configure("Negrita.TLabel", font=(FUENTE, 10, "bold"))
    st.configure("Nota.TLabel", font=(FUENTE, 9), foreground=GRIS)
    st.configure("Adv.TLabel", font=(FUENTE, 9), foreground=AMBAR)
    st.configure("Aviso.TLabel", font=(FUENTE, 10, "bold"), foreground=AMBAR, background=FONDO_ADV,
                 padding=(10, 6))
    st.configure("Tarjeta.TLabel", background=BLANCO)
    st.configure("TarjetaNota.TLabel", background=BLANCO, foreground=GRIS, font=(FUENTE, 9))
    st.configure("TarjetaTitulo.TLabel", background=BLANCO, font=(FUENTE, 11, "bold"))
    st.configure("TLabelframe", background=FONDO, bordercolor=BORDE)
    st.configure("TLabelframe.Label", background=FONDO, foreground=TEXTO, font=(FUENTE, 10, "bold"))
    st.configure("TNotebook", background=FONDO, borderwidth=0, tabmargins=(4, 4, 4, 0))
    st.configure("TNotebook.Tab", padding=(14, 6), font=(FUENTE, 10))
    st.map("TNotebook.Tab", background=[("selected", BLANCO), ("!selected", "#e5e7eb")],
           foreground=[("selected", ACENTO_OSCURO)])
    st.configure("TButton", padding=(10, 4))
    st.configure("Accion.TButton", font=(FUENTE, 10, "bold"), foreground=BLANCO, background=ACENTO,
                 bordercolor=ACENTO, padding=(14, 6))
    st.map("Accion.TButton", background=[("disabled", "#93c5fd"), ("active", ACENTO_OSCURO)])
    st.configure("Enlace.TButton", foreground=ACENTO_OSCURO, padding=(6, 2))
    st.configure("Treeview", rowheight=24, background=BLANCO, fieldbackground=BLANCO)
    st.configure("Treeview.Heading", font=(FUENTE, 9, "bold"), background="#e5e7eb")
    st.configure("TEntry", fieldbackground=BLANCO, padding=(4, 2))
    st.configure("TCheckbutton", background=FONDO)
    st.configure("Tarjeta.TCheckbutton", background=BLANCO)
    st.configure("TRadiobutton", background=FONDO)


# ---------------------------------------------------------------------------
# Números en formato colombiano
# ---------------------------------------------------------------------------

_RE_MILES = re.compile(r"^-?[1-9]\d{0,2}(\.\d{3})+$")


def leer_numero(texto: str, nombre: str) -> float:
    """Convierte texto a número aceptando ``3.463,5``, ``3463.5``, ``5.000.000`` o ``0,1``.

    Un texto solo con puntos en grupos de tres (``3.463``, ``1.000``) se toma como
    separador de miles; en otro caso el punto es decimal.
    """
    t = (texto or "").strip()
    for ch in ("$", " ", " ", "%", "COP", "USDT"):
        t = t.replace(ch, "")
    if not t:
        raise ValueError(f"{nombre}: el campo está vacío.")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(",") > 1:
        t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif _RE_MILES.match(t):
        t = t.replace(".", "")
    try:
        v = float(t)
    except ValueError:
        raise ValueError(f"{nombre}: «{texto}» no es un número válido.") from None
    if not math.isfinite(v):
        raise ValueError(f"{nombre}: «{texto}» no es un número finito.")
    return v


def num_a_texto(v: float) -> str:
    """Número a texto editable en formato colombiano, sin ceros sobrantes."""
    if float(v).is_integer():
        return fmt_num(v, 0)
    return fmt_num(v, 4).rstrip("0").rstrip(",")


def parsear_filas(texto: str, n: int) -> list[int]:
    """Convierte ``"1,3,5-7"`` en índices base 0 ordenados y sin repetir (filas de 1 a ``n``)."""
    filas: set[int] = set()
    for parte in re.split(r"[,;\s]+", (texto or "").strip()):
        if not parte:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", parte)
        if not m:
            raise ValueError(f"Filas: «{parte}» no es válido (use p. ej. 1,3,5-7).")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a > b:
            a, b = b, a
        if a < 1 or b > n:
            raise ValueError(f"Filas: deben estar entre 1 y {n}.")
        filas.update(range(a - 1, b))
    if not filas:
        raise ValueError("Filas: escriba al menos una fila (p. ej. 1,3,5-7).")
    return sorted(filas)


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

class Ayuda:
    """Globo de ayuda que aparece al pasar el mouse sobre un widget. ``texto`` se puede cambiar."""

    def __init__(self, widget: tk.Widget, texto: str, ancho: int = 380):
        self.widget, self.texto, self.ancho = widget, texto, ancho
        self._ventana: tk.Toplevel | None = None
        widget.bind("<Enter>", self._mostrar, add="+")
        widget.bind("<Leave>", self._ocultar, add="+")
        widget.bind("<ButtonPress>", self._ocultar, add="+")

    def _mostrar(self, _e=None):
        if self._ventana or not self.texto:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        v = self._ventana = tk.Toplevel(self.widget)
        v.wm_overrideredirect(True)
        v.wm_geometry(f"+{x}+{y}")
        tk.Label(v, text=self.texto, justify="left", wraplength=self.ancho, background=FONDO_TIP,
                 foreground=TEXTO, relief="solid", borderwidth=1, padx=8, pady=6,
                 font=(FUENTE, 9)).pack()

    def _ocultar(self, _e=None):
        if self._ventana:
            self._ventana.destroy()
            self._ventana = None


def icono_ayuda(master, texto: str, fondo: str = FONDO) -> tk.Label:
    """Pequeño «?» circular con globo de ayuda."""
    lbl = tk.Label(master, text="?", font=(FUENTE, 8, "bold"), foreground=BLANCO, background="#9ca3af",
                   width=2, cursor="question_arrow", padx=0, pady=0)
    lbl.configure(highlightthickness=0)
    lbl.ayuda = Ayuda(lbl, texto)
    return lbl


class MarcoDesplazable(ttk.Frame):
    """Marco con barra de desplazamiento vertical; el contenido va en ``interior``."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=FONDO)
        barra = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.interior = ttk.Frame(self.canvas)
        self._ventana = self.canvas.create_window(0, 0, window=self.interior, anchor="nw")
        self.canvas.configure(yscrollcommand=barra.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.interior.bind("<Configure>",
                           lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._ventana, width=e.width))
        self.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._rueda))
        self.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _rueda(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")


class Tarjeta(ttk.Frame):
    """Tarjeta blanca con un título, un valor grande y un detalle pequeño."""

    def __init__(self, master, titulo: str, ayuda: str = ""):
        super().__init__(master, style="Tarjeta.TFrame", padding=(14, 10))
        cab = ttk.Frame(self, style="Tarjeta.TFrame", padding=0)
        cab.configure(relief="flat", borderwidth=0)
        cab.pack(fill="x")
        ttk.Label(cab, text=titulo, style="TarjetaNota.TLabel").pack(side="left")
        if ayuda:
            icono_ayuda(cab, ayuda).pack(side="right")
        self.lbl_valor = tk.Label(self, text="-", font=(FUENTE, 17, "bold"), background=BLANCO,
                                  foreground=TEXTO, anchor="w", justify="left", wraplength=250)
        self.lbl_valor.pack(fill="x", pady=(2, 0))
        self.lbl_detalle = ttk.Label(self, text="", style="TarjetaNota.TLabel", wraplength=240,
                                     justify="left")
        self.lbl_detalle.pack(fill="x")

    def poner(self, valor: str, detalle: str = "", color: str = TEXTO) -> None:
        """Actualiza el contenido de la tarjeta."""
        self.lbl_valor.configure(text=valor, foreground=color)
        self.lbl_detalle.configure(text=detalle)

    @property
    def valor(self) -> str:
        return self.lbl_valor.cget("text")


def texto_lectura(master, alto: int = 10, tabs: tuple = ()) -> tk.Text:
    """Cuadro de texto de solo lectura con las etiquetas de formato comunes."""
    t = tk.Text(master, height=alto, wrap="word", font=(FUENTE, 10), relief="flat", padx=12, pady=10,
                background=BLANCO, foreground=TEXTO, borderwidth=0, highlightthickness=1,
                highlightbackground=BORDE, tabs=tabs or ())
    t.tag_configure("h1", font=(FUENTE, 12, "bold"), spacing1=10, spacing3=4)
    t.tag_configure("h2", font=(FUENTE, 10, "bold"), spacing1=6)
    t.tag_configure("concepto", foreground="#374151")
    t.tag_configure("valor", font=("Consolas", 10))
    t.tag_configure("adv", foreground=AMBAR)
    t.tag_configure("nota", foreground=GRIS, font=(FUENTE, 9, "italic"))
    t.tag_configure("gana", foreground=VERDE)
    t.tag_configure("pierde", foreground=ROJO)
    t.tag_configure("vineta", lmargin1=8, lmargin2=22, spacing1=2)
    for v, color in COLOR_VEREDICTO.items():
        t.tag_configure(v, foreground=color)
    t.configure(state="disabled")
    return t


def escribir(t: tk.Text, partes: list[tuple[str, tuple]] | str) -> None:
    """Reemplaza el contenido de un texto de solo lectura por ``partes`` (texto, etiquetas)."""
    if isinstance(partes, str):
        partes = [(partes, ())]
    t.configure(state="normal")
    t.delete("1.0", "end")
    for texto, tags in partes:
        t.insert("end", texto, tags)
    t.configure(state="disabled")
