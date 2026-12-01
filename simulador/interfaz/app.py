"""Ventana principal del simulador educativo de compra -> venta de USDT con COP.

Uso (desde la carpeta del proyecto):
    python -m simulador            abre la interfaz
    python -m simulador --smoke    prueba automática de punta a punta (sin red) y se cierra

Pestañas: Inicio, 1 · Mi configuración, 2 · Precios del mercado, 3 · Mis operaciones,
4 · Resultados, 5 · Gráficos, 6 · Maker (COP), 7 · Mi cuenta y movimientos, 8 · Bot P2P (asistente de
precios en simulación), 9 · Reporte y Libro y Ayuda. Las fórmulas están en ``simulador/motor.py``
(sección 5 de ``investigacion/investigacion_dolar.md``).

Al abrir (salvo en ``--smoke``): a los 5 s se revisan las comisiones P2P (y cada 6 h mientras esté
abierta) y a los 10 s el radar mensual si ya pasaron 30 días; todo en hilos, sin ventanas.

Aviso: herramienta educativa. No es asesoría financiera, tributaria ni legal.
"""

from __future__ import annotations

import queue
import sys
import tkinter as tk
from tkinter import messagebox, ttk
import traceback

from .. import motor
from ..motor import Parametros, fmt_cop
from .comun import configurar_estilos
from .pestana_config import ConfigMixin
from .pestana_cuenta import CuentaMixin
from .pestana_graficos import GraficosMixin
from .pestana_inicio import AyudaMixin, InicioMixin
from .pestana_bot import BotMixin
from .pestana_libro import LibroMixin
from .pestana_maker import MakerMixin
from .pestana_mercado import MercadoMixin
from .pestana_radar import RadarMixin
from .pestana_operaciones import OperacionesMixin
from .pestana_resultados import ResultadosMixin
from .smoke import SmokeMixin
from .textos import AVISO_EDUCATIVO


class App(InicioMixin, RadarMixin, ConfigMixin, MercadoMixin, OperacionesMixin, ResultadosMixin,
          GraficosMixin, MakerMixin, CuentaMixin, BotMixin, LibroMixin, AyudaMixin, SmokeMixin, tk.Tk):
    """Ventana principal. Cada pestaña vive en su propio módulo (mixins)."""

    N_OPERACIONES = 10

    def __init__(self, smoke: bool = False):
        tk.Tk.__init__(self)
        self.smoke = smoke
        self.errores_callback: list[str] = []
        self.title("Simulador USDT/COP · compra y venta (educativo)")
        self.geometry("1280x860")
        self.minsize(1000, 660)
        configurar_estilos(self)

        self.resultados: list[motor.ResultadoOperacion] = []
        self.resumen: motor.Resumen | None = None
        self.params_usados: Parametros | None = None
        self._cola: queue.Queue = queue.Queue()

        self._encabezado()
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(4, 0))
        self._tab_inicio()
        self._tab_config()
        self._tab_mercado()
        self._tab_operaciones()
        self._tab_resultados()
        self._tab_graficos()
        self._tab_maker()
        self._tab_cuenta()
        self._tab_bot()
        self._tab_libro()
        self._tab_ayuda()

        self.var_estado = tk.StringVar(value="Listo.")
        ttk.Label(self, textvariable=self.var_estado, style="Nota.TLabel", anchor="w",
                  padding=(12, 4)).pack(fill="x", side="bottom")
        self.bind("<F5>", lambda _e: self.analizar())
        self.after(150, self._revisar_cola)
        self._refrescar_radar()
        if not smoke:
            from .. import comisiones, radar
            self.after(comisiones.RETARDO_INICIO_S * 1000, self._revisar_comisiones_al_abrir)
            self.after(60_000, self._tick_comisiones)
            self.after(radar.RETARDO_INICIO_S * 1000, self._radar_al_abrir)

        # Primer cálculo con el ejemplo para que Inicio, Resultados y Gráficos no salgan vacíos.
        self.analizar(silencioso=True)
        self._vigilar_cambios()
        self._estado("Listo. Se cargaron 10 operaciones de ejemplo ya calculadas; edítelas y pulse «Calcular» (F5).")

    # ----------------------------------------------------------- encabezado
    def _encabezado(self):
        cab = ttk.Frame(self, padding=(16, 12, 16, 4))
        cab.pack(fill="x")
        textos = ttk.Frame(cab)
        textos.pack(side="left")
        ttk.Label(textos, text="Simulador de compra y venta de USDT", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(textos, text=AVISO_EDUCATIVO, style="Nota.TLabel").pack(anchor="w")
        ttk.Button(cab, text="▶  Calcular (F5)", style="Accion.TButton",
                   command=self.analizar).pack(side="right")
        ttk.Button(cab, text="? Ayuda", command=lambda: self.nb.select(self.tab_ayuda)).pack(side="right", padx=8)

        self.banda_pendiente = ttk.Frame(self, padding=(16, 0))
        ttk.Label(self.banda_pendiente, style="Aviso.TLabel",
                  text="Cambió algunos datos: pulse «Calcular» para actualizar los resultados.").pack(
            side="left", fill="x", expand=True)
        ttk.Button(self.banda_pendiente, text="Calcular ahora", command=self.analizar).pack(side="left", padx=6)
        self.hay_pendiente = False

    def _vigilar_cambios(self):
        """Marca «cambios sin calcular» cuando se edita la configuración o una operación."""
        variables = list(self.vars_param.values())
        for fila in self.filas_op:
            variables += [fila.compra, fila.venta, fila.monto, fila.unidad]
            for var in (fila.compra, fila.monto, fila.unidad):  # precio medio del margen sin cupo
                var.trace_add("write", lambda *_a: self._actualizar_tope())
        for var in variables:
            var.trace_add("write", lambda *_a: self._marcar_pendiente(True))
        self._actualizar_tope()

    def _marcar_pendiente(self, valor: bool):
        if valor == self.hay_pendiente:
            return
        self.hay_pendiente = valor
        if valor:
            self.banda_pendiente.pack(fill="x", before=self.nb, pady=(4, 0))
        else:
            self.banda_pendiente.pack_forget()

    # ----------------------------------------------------------- utilidades
    def report_callback_exception(self, exc, val, tb):
        """Errores en callbacks de Tk: se registran (smoke) o se muestran al usuario."""
        texto = "".join(traceback.format_exception(exc, val, tb))
        self.errores_callback.append(texto)
        if not self.smoke:
            messagebox.showerror("Error inesperado", texto[-1500:])

    def _error(self, titulo: str, mensaje: str):
        """Muestra un error (en modo smoke lo convierte en excepción)."""
        if self.smoke:
            raise RuntimeError(f"{titulo}: {mensaje}")
        messagebox.showerror(titulo, mensaje, parent=self)

    def _estado(self, texto: str):
        self.var_estado.set(texto)

    def _revisar_cola(self):
        """Recoge resultados de hilos (Tk solo se toca desde el hilo principal)."""
        try:
            while True:
                tipo, datos = self._cola.get_nowait()
                if tipo == "precios":
                    self._mostrar_precios(datos)
                elif tipo == "p2p":
                    self._mostrar_p2p(datos)
                elif tipo == "credenciales":
                    self._mostrar_credenciales(datos)
                elif tipo == "prueba_cred":
                    self._mostrar_prueba_credenciales(datos)
                elif tipo == "cuenta_progreso":
                    self._progreso_cuenta(datos)
                elif tipo == "cuenta_fin":
                    self._fin_sync_cuenta(datos)
                elif tipo == "bot_mercado":
                    self._fin_diagnostico_bot(datos)
                elif tipo == "comisiones":
                    self._fin_revision_comisiones(datos)
                elif tipo == "radar":
                    self._fin_radar(datos)
                elif tipo == "libro_progreso":
                    self._progreso_libro(datos)
                elif tipo == "libro_fin":
                    self._fin_enriquecimiento(datos)
        except queue.Empty:
            pass
        self.after(150, self._revisar_cola)

    # ----------------------------------------------------------- cálculo
    def analizar(self, silencioso: bool = False) -> bool:
        """Lee configuración y operaciones, simula y actualiza todas las pestañas."""
        try:
            p = self.leer_parametros()
            ops = self.leer_operaciones()
            resultados, resumen = motor.simular(ops, p)
        except ValueError as e:
            self._error("No se pudo calcular", f"Revise estos datos:\n\n{e}")
            return False
        self.resultados, self.resumen, self.params_usados = resultados, resumen, p
        self.estados_usados = dict(self.estados_activos)
        self._mostrar_en_operaciones()
        self._mostrar_analisis()
        self._actualizar_graficos()
        self._actualizar_inicio()
        self._marcar_pendiente(False)
        actual = self.nb.select()
        quedarse = {str(t) for t in (self.tab_inicio, self.tab_operaciones, self.tab_analisis, self.tab_graficos)}
        if not silencioso and not self.smoke and actual not in quedarse:
            self.nb.select(self.tab_analisis)
        self._estado(f"Calculado: {resumen.n_gana} ganan, {resumen.n_equilibrio} quedan igual, "
                     f"{resumen.n_pierde} pierden. Resultado total {fmt_cop(resumen.neto_total, signo=True)}.")
        return True


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada. Con ``--smoke`` ejecuta la prueba automática y devuelve 0/1."""
    argv = sys.argv[1:] if argv is None else argv
    smoke = "--smoke" in argv
    app = App(smoke=smoke)
    if not smoke:
        app.mainloop()
        return 0
    for flujo in (sys.stdout, sys.stderr):  # consolas cp1252: no fallar por símbolos como ⚠
        if flujo is not None and hasattr(flujo, "reconfigure"):
            flujo.reconfigure(errors="replace")
    try:
        for linea in app.ejecutar_smoke():
            print("  -", linea)
        print("SMOKE OK")
        return 0
    except Exception:
        traceback.print_exc()
        print("SMOKE FALLO")
        return 1
    finally:
        app.destroy()


__all__ = ["App", "main"]
