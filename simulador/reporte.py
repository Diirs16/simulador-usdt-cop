"""Reporte resumido P2P USDT/COP por rango de fechas (``investigacion/investigacion_bot_p2p.md`` §4.1).

Fuente: ``movimientos.db`` con ``fuente='p2p'``, ``estado_final=1``, ``cuenta_en_totales=1`` y par
``USDT/COP``. Rango en hora de Colombia (UTC−5 fija, ``ZONA_CO``): desde las 00:00 del día inicial
hasta las 23:59:59.999 del día final. Todo en ``Decimal``; se redondea solo al mostrar.

* **Balance en COP** = COP recibidos − COP pagados: es FLUJO DE CAJA, no ganancia, si queda inventario.
* **Ganancia realizada (USDT)** (fórmula del informe, se muestra en pantalla):
  ``v = min(USDT neto comprado, USDT vendido bruto + comisión)``;
  ``ganancia = (tasa_venta − tasa_compra) × v / tasa_venta − comisiones``.
* **Comisiones:** las que traen las órdenes (``commission``: maker 0,25 % o taker 0,07 USDT fijos),
  no una suposición.
* **4x1000:** opcional y aparte (es un dato bancario que Binance no reporta).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from . import movimientos as mv

CERO = Decimal(0)
PAR = "USDT/COP"
FORMULA_GANANCIA = ("v = mín(USDT neto comprado, USDT vendido + comisión); "
                    "ganancia = (tasa venta − tasa compra) × v ÷ tasa venta − comisiones")


@dataclass(frozen=True)
class Reporte:
    desde_ms: int
    hasta_ms: int
    n_ordenes: int
    n_compras: int
    n_ventas: int
    usdt_comprado: Decimal          # bruto
    usdt_vendido: Decimal           # bruto
    comision_compras: Decimal
    comision_ventas: Decimal
    usdt_neto_comprado: Decimal     # bruto − comisión
    usdt_neto_vendido: Decimal      # bruto + comisión (lo que salió del saldo)
    cop_pagado: Decimal
    cop_recibido: Decimal
    tasa_compra: Decimal | None     # Σ COP / Σ USDT bruto
    tasa_venta: Decimal | None
    gmf_pct: Decimal | None = None
    avisos: tuple[str, ...] = field(default_factory=tuple)

    @property
    def comision_total(self) -> Decimal:
        return self.comision_compras + self.comision_ventas

    @property
    def balance_cop(self) -> Decimal:
        """Flujo de caja (no ganancia si queda inventario)."""
        return self.cop_recibido - self.cop_pagado

    @property
    def spread_pct(self) -> Decimal | None:
        """(tasa venta − tasa compra) / tasa compra, como fracción."""
        if not self.tasa_compra or self.tasa_venta is None:
            return None
        return (self.tasa_venta - self.tasa_compra) / self.tasa_compra

    @property
    def inventario_usdt(self) -> Decimal:
        return self.usdt_neto_comprado - self.usdt_neto_vendido

    @property
    def volumen_realizado(self) -> Decimal:
        return min(self.usdt_neto_comprado, self.usdt_neto_vendido)

    @property
    def ganancia_usdt(self) -> Decimal | None:
        if self.tasa_compra is None or not self.tasa_venta:
            return None
        v = self.volumen_realizado
        return (self.tasa_venta - self.tasa_compra) * v / self.tasa_venta - self.comision_total

    @property
    def gmf_cop(self) -> Decimal | None:
        """4x1000 estimado sobre lo pagado en compras (débitos), si se pidió."""
        if self.gmf_pct is None:
            return None
        return self.cop_pagado * self.gmf_pct / 100

    def filas(self) -> list[tuple[str, object, str]]:
        """(métrica, valor Decimal/int/None, nota) para mostrar o exportar."""
        filas = [
            ("Total de órdenes", self.n_ordenes, "P2P USDT/COP completadas en el rango"),
            ("Compras", self.n_compras, ""),
            ("Ventas", self.n_ventas, ""),
            ("USDT comprado (bruto)", self.usdt_comprado, ""),
            ("USDT vendido (bruto)", self.usdt_vendido, ""),
            ("Comisión en compras (USDT)", self.comision_compras, "lo que traen las órdenes"),
            ("Comisión en ventas (USDT)", self.comision_ventas, "lo que traen las órdenes"),
            ("Comisión total (USDT)", self.comision_total, ""),
            ("USDT neto comprado", self.usdt_neto_comprado, "bruto − comisión"),
            ("USDT neto vendido", self.usdt_neto_vendido, "bruto + comisión"),
            ("COP pagado en compras", self.cop_pagado, ""),
            ("COP recibido en ventas", self.cop_recibido, ""),
            ("Balance en COP", self.balance_cop, "flujo de caja, NO ganancia si queda inventario"),
            ("Tasa promedio de compra", self.tasa_compra, "ponderada: Σ COP ÷ Σ USDT"),
            ("Tasa promedio de venta", self.tasa_venta, "ponderada: Σ COP ÷ Σ USDT"),
            ("Spread %", None if self.spread_pct is None else self.spread_pct * 100, "(venta − compra) ÷ compra"),
            ("USDT en inventario", self.inventario_usdt, "neto comprado − neto vendido"),
            ("Ganancia realizada (USDT)", self.ganancia_usdt, FORMULA_GANANCIA),
        ]
        if self.gmf_pct is not None:
            filas.append(("4x1000 estimado (COP, aparte)", self.gmf_cop,
                          f"{mv.fmt_monto(self.gmf_pct)} % de lo pagado; dato bancario, no de Binance"))
        return filas


def _rango(desde, hasta) -> tuple[int, int]:
    desde_ms = desde if isinstance(desde, int) else mv.fecha_a_ms(desde)
    hasta_ms = hasta if isinstance(hasta, int) else mv.fecha_a_ms(hasta, fin_del_dia=True)
    if desde_ms > hasta_ms:
        raise ValueError("La fecha «Desde» es posterior a «Hasta».")
    return desde_ms, hasta_ms


def ordenes_rango(base: mv.BaseMovimientos, desde_ms: int, hasta_ms: int) -> list[mv.Movimiento]:
    return [m for m in base.consultar(mv.Filtro(desde_ms=desde_ms, hasta_ms=hasta_ms))
            if m.fuente == "p2p" and m.estado_final and m.cuenta_en_totales and m.par == PAR]


def calcular(movs, desde_ms: int, hasta_ms: int, gmf_pct: Decimal | None = None) -> Reporte:
    compras = [m for m in movs if m.direccion == mv.ENTRADA]
    ventas = [m for m in movs if m.direccion == mv.SALIDA]
    avisos = []

    def suma(lista, fn):
        return sum((fn(m) for m in lista), CERO)

    sin_cop = [m for m in movs if m.monto_contra is None]
    if sin_cop:
        avisos.append(f"{len(sin_cop)} orden(es) sin total en COP: no entran en tasas ni en COP.")
    con_cop_c = [m for m in compras if m.monto_contra is not None]
    con_cop_v = [m for m in ventas if m.monto_contra is not None]
    usdt_c_tasa, usdt_v_tasa = suma(con_cop_c, lambda m: m.monto_bruto), suma(con_cop_v, lambda m: m.monto_bruto)
    cop_pagado, cop_recibido = suma(con_cop_c, lambda m: m.monto_contra), suma(con_cop_v, lambda m: m.monto_contra)
    return Reporte(
        desde_ms=desde_ms, hasta_ms=hasta_ms, n_ordenes=len(compras) + len(ventas), n_compras=len(compras),
        n_ventas=len(ventas), usdt_comprado=suma(compras, lambda m: m.monto_bruto),
        usdt_vendido=suma(ventas, lambda m: m.monto_bruto),
        comision_compras=suma(compras, lambda m: m.comision if m.moneda_comision in (None, "USDT") else CERO),
        comision_ventas=suma(ventas, lambda m: m.comision if m.moneda_comision in (None, "USDT") else CERO),
        usdt_neto_comprado=suma(compras, lambda m: m.monto_neto), usdt_neto_vendido=suma(ventas, lambda m: m.monto_neto),
        cop_pagado=cop_pagado, cop_recibido=cop_recibido,
        tasa_compra=(cop_pagado / usdt_c_tasa) if usdt_c_tasa else None,
        tasa_venta=(cop_recibido / usdt_v_tasa) if usdt_v_tasa else None,
        gmf_pct=gmf_pct, avisos=tuple(avisos))


def generar(base: mv.BaseMovimientos, desde, hasta, gmf_pct: Decimal | None = None) -> Reporte:
    """Reporte del rango (``desde``/``hasta`` como ``AAAA-MM-DD`` o ms). Rangos vacíos no fallan."""
    desde_ms, hasta_ms = _rango(desde, hasta)
    return calcular(ordenes_rango(base, desde_ms, hasta_ms), desde_ms, hasta_ms, gmf_pct)


def fmt(valor, decimales: int = 2) -> str:
    """Formato colombiano para mostrar (único lugar donde se redondea)."""
    if valor is None:
        return "—"
    if isinstance(valor, int):
        return f"{valor:,}".replace(",", ".")
    q = valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    signo = "-" if q < 0 else ""
    entero, _, frac = format(abs(q), "f").partition(".")
    return f"{signo}{int(entero):,}".replace(",", ".") + (f",{frac}" if frac else "")
