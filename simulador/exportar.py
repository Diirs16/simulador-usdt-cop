"""Exportación del análisis a CSV (detalle por operación) y a Markdown (resumen)."""

from __future__ import annotations

import csv
from dataclasses import fields
from datetime import datetime

from .motor import (COSTO_COMISION_COMPRA, COSTO_COMISION_VENTA, COSTO_FIJOS, COSTO_GMF_COMPRA,
                    COSTO_GMF_RETIRO, COSTO_RED, COSTO_SLIPPAGE_COMPRA, COSTO_SLIPPAGE_VENTA,
                    ESTADOS_CON_ADVERTENCIA, PARAM_INFO, Parametros, Resumen, ResultadoOperacion,
                    fmt_cop, fmt_num, fmt_pct, generar_conclusiones)

_COLUMNAS = [
    ("operacion", lambda r: r.indice),
    ("precio_compra", lambda r: r.operacion.precio_compra),
    ("precio_venta", lambda r: r.operacion.precio_venta),
    ("monto", lambda r: r.operacion.monto),
    ("unidad", lambda r: r.operacion.unidad),
    ("capital_cop", lambda r: r.capital),
    ("usdt_netos", lambda r: r.usdt_netos),
    ("costo_bruto_cop", lambda r: r.costo_bruto),
    ("comision_compra_cop", lambda r: r.comision_compra),
    ("gmf_entrada_cop", lambda r: r.gmf_entrada),
    ("red_cop", lambda r: r.red),
    ("slippage_compra_cop", lambda r: r.slippage_compra),
    ("slippage_venta_cop", lambda r: r.slippage_venta),
    ("ingreso_bruto_cop", lambda r: r.ingreso_bruto),
    ("comision_venta_cop", lambda r: r.comision_venta),
    ("gmf_salida_cop", lambda r: r.gmf_salida),
    ("fijos_cop", lambda r: r.fijos),
    ("costos_totales_cop", lambda r: r.costo_total),
    ("neto_cop", lambda r: r.neto_cop),
    ("neto_pct", lambda r: r.neto_pct * 100),
    ("punto_equilibrio", lambda r: r.ps_min),
    ("precio_objetivo", lambda r: r.ps_objetivo),
    ("precio_max_compra", lambda r: r.pb_max),
    ("spread_minimo", lambda r: r.spread_minimo),
    ("margen_sobre_equilibrio", lambda r: r.margen_equilibrio),
    ("cupo_gmf_acumulado", lambda r: r.acumulado_despues),
    ("veredicto", lambda r: r.veredicto),
]


def _celda(v):
    """Números con coma decimal (Excel en español); texto sin cambios."""
    if isinstance(v, float):
        return f"{v:.4f}".replace(".", ",")
    return v


def exportar_csv(ruta: str, resultados: list[ResultadoOperacion], resumen: Resumen) -> None:
    """Escribe una fila por operación y una fila de totales (separador ';', UTF-8 con BOM)."""
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([c for c, _ in _COLUMNAS])
        for r in resultados:
            w.writerow([_celda(fn(r)) for _, fn in _COLUMNAS])
        tot = ["TOTAL", "", "", "", "", _celda(resumen.capital_total), ""]
        tot += [""]  # costo bruto
        c = resumen.costos_totales
        tot += [_celda(c[COSTO_COMISION_COMPRA]), _celda(c[COSTO_GMF_COMPRA]), _celda(c[COSTO_RED]),
                _celda(c[COSTO_SLIPPAGE_COMPRA]), _celda(c[COSTO_SLIPPAGE_VENTA]), "",
                _celda(c[COSTO_COMISION_VENTA]), _celda(c[COSTO_GMF_RETIRO]), _celda(c[COSTO_FIJOS]),
                _celda(sum(c.values())), _celda(resumen.neto_total),
                _celda(resumen.neto_pct_total * 100)]
        tot += [""] * (len(_COLUMNAS) - len(tot))
        w.writerow(tot)


def exportar_md(ruta: str, resultados: list[ResultadoOperacion], resumen: Resumen,
                p: Parametros, estados: dict[str, dict] | None = None) -> None:
    """Escribe un resumen legible en Markdown con parámetros, tabla y conclusiones.

    ``estados`` reemplaza el estado de confianza de algunos parámetros (perfil activo)."""
    L = []
    L.append("# Resumen del simulador USDT/COP")
    L.append("")
    L.append(f"Generado: {datetime.now():%Y-%m-%d %H:%M}. "
             "**Herramienta educativa; no es asesoría financiera, tributaria ni legal.**")
    L.append("")
    L.append("## Parámetros usados")
    L.append("")
    L.append("| Parámetro | Valor | Estado |")
    L.append("|---|---|---|")
    for f in fields(p):
        info = {**PARAM_INFO.get(f.name, {}), **(estados or {}).get(f.name, {})}
        v = getattr(p, f.name)
        valor = ("sí" if v else "no") if isinstance(v, bool) else f"{fmt_num(v, 4).rstrip('0').rstrip(',')} {info.get('unidad', '')}"
        estado = info.get("estado", "")
        if estado in ESTADOS_CON_ADVERTENCIA:
            estado = f"**{estado}** (advertencia)"
        L.append(f"| {info.get('etiqueta', f.name)} | {valor} | {estado} |")
    L.append("")
    L.append("## Operaciones")
    L.append("")
    L.append("| # | Compra | Venta | Capital | Neto COP | Neto % | Equilibrio | Margen | Veredicto |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in resultados:
        L.append(f"| {r.indice} | {fmt_num(r.operacion.precio_compra, 2)} | {fmt_num(r.operacion.precio_venta, 2)} "
                 f"| {fmt_cop(r.capital)} | {fmt_cop(r.neto_cop, signo=True)} | {fmt_pct(r.neto_pct, 3, True)} "
                 f"| {fmt_num(r.ps_min, 2)} | {fmt_num(r.margen_equilibrio, 2)} | {r.veredicto} |")
    L.append(f"| **Total** | | | {fmt_cop(resumen.capital_total)} | **{fmt_cop(resumen.neto_total, signo=True)}** "
             f"| {fmt_pct(resumen.neto_pct_total, 3, True)} | | | |")
    L.append("")
    L.append("## Costos totales por concepto")
    L.append("")
    L.append("| Concepto | COP |")
    L.append("|---|---|")
    for k, v in sorted(resumen.costos_totales.items(), key=lambda kv: kv[1], reverse=True):
        L.append(f"| {k} | {fmt_cop(v)} |")
    L.append("")
    L.append("## Conclusiones")
    L.append("")
    L.append(generar_conclusiones(resultados, resumen, p))
    L.append("")
    L.append("> El precio real de un anuncio P2P con Nequi, Bancolombia o Daviplata puede diferir de las "
             "referencias usadas. Verifique comisiones y 4x1000 con cada entidad y consulte a un contador.")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
