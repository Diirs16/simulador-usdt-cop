"""Binance simulado (sin red) para las pruebas y para ``python -m simulador --smoke``.

:class:`TransporteSimulado` se pasa como ``transporte`` a
:class:`simulador.binance_privado.ClienteBinanceSoloLectura`: responde cada ruta de lectura con
datos de ejemplo fechados respecto a ``ahora_ms`` y respeta ventanas de fecha y paginación.

Totales esperados de los datos de ejemplo (solo movimientos completados):

* Entradas USDT 299,8 (depósito 100 + P2P compra 200 − 0,2 de comisión), BTC 0,000999, BNB 0,02.
* Salidas USDT 225,25 (retiro 49 + 1 de red, P2P venta 100 + 0,25, Spot 60, Convert 10, Pay 5).
* Comisiones USDT 1,45 y BTC 0,000001. 12 movimientos en total (incluye un depósito pendiente,
  una venta P2P cancelada y una transferencia interna, que no suman). La compra P2P es TAKER
  (``takerCommission``) y la venta es MAKER (0,25 % = 0,25 USDT sobre 100).

Además (todo sin red): :func:`anuncios_p2p_simulados` (mercado P2P USDT/COP con los casos trampa del
informe), el detalle de orden P2P (con datos personales que NO deben guardarse), la respuesta del
vigilante de comisiones y feeds RSS/Atom de ejemplo para el radar.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import urllib.parse

from . import binance_privado as bp
from .api import ErrorConsulta
from .comisiones import respuesta_ejemplo as respuesta_comisiones  # noqa: F401 - para pruebas y smoke
from .radar import respuesta_google_ejemplo, respuesta_youtube_ejemplo  # noqa: F401

DIA_MS = 86_400_000

PERMISOS_LECTURA = {"ipRestrict": True, "createTime": 1_700_000_000_000, "enableReading": True,
                    "enableWithdrawals": False, "enableInternalTransfer": False,
                    "enableMargin": False, "enableFutures": False, "permitsUniversalTransfer": False,
                    "enableVanillaOptions": False, "enableFixApiTrade": False,
                    "enableFixReadOnly": False, "enableSpotAndMarginTrading": False,
                    "enablePortfolioMarginTrading": False}


def _utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class TransporteSimulado:
    """Transporte falso. ``fallar`` (``ErrorConsulta``) se lanza en toda petición de ``rutas_falla``
    (o en todas si es ``None``); ``vacio`` responde listas vacías."""

    def __init__(self, ahora_ms: int, permisos: dict | None = None, fallar: Exception | None = None,
                 rutas_falla: set[str] | None = None, vacio: bool = False):
        self.ahora = int(ahora_ms)
        self.permisos = PERMISOS_LECTURA if permisos is None else permisos
        self.fallar, self.rutas_falla, self.vacio = fallar, rutas_falla, vacio
        self.peticiones: list[tuple[str, str, dict]] = []   # (método, ruta, parámetros sin firma)
        a = self.ahora
        self.cuenta = {"balances": [{"asset": "USDT", "free": "150.5", "locked": "0"},
                                    {"asset": "BTC", "free": "0.000999", "locked": "0"},
                                    {"asset": "XYZ", "free": "1", "locked": "0"}]}
        self.fondos = [{"asset": "USDT", "free": "320.75", "locked": "0", "freeze": "10",
                        "withdrawing": "0", "btcValuation": "0"}]
        self.depositos = [
            {"id": "dep1", "amount": "100", "coin": "USDT", "network": "TRX", "status": 1,
             "address": "Tdireccion", "txId": "0xabc", "insertTime": a - 40 * DIA_MS, "transferType": 0},
            {"id": "dep2", "amount": "50", "coin": "USDT", "network": "BSC", "status": 0,
             "address": "0xdireccion", "txId": "0x123", "insertTime": a - 1 * DIA_MS, "transferType": 0},
        ]
        self.retiros = [{"id": "ret1", "amount": "49", "transactionFee": "1", "coin": "USDT",
                         "network": "TRX", "status": 6, "address": "Totra", "txId": "0xdef",
                         "applyTime": _utc(a - 20 * DIA_MS), "transferType": 0}]
        self.p2p = {
            "BUY": [{"orderNumber": "P1", "advNo": "A1", "tradeType": "BUY", "asset": "USDT", "fiat": "COP",
                     "fiatSymbol": "$", "amount": "200", "totalPrice": "700000", "unitPrice": "3500",
                     "orderStatus": "COMPLETED", "createTime": a - 100 * DIA_MS, "commission": "0",
                     "takerCommissionRate": "0.001", "takerCommission": "0.2",
                     "counterPartNickName": "VendedorX", "advertisementRole": "TAKER"}],
            "SELL": [{"orderNumber": "P2", "advNo": "A2", "tradeType": "SELL", "asset": "USDT",
                      "fiat": "COP", "amount": "100", "totalPrice": "355000", "unitPrice": "3550",
                      "orderStatus": "COMPLETED", "createTime": a - 10 * DIA_MS, "commission": "0.25",
                      "counterPartNickName": "CompradorY", "advertisementRole": "MAKER"},
                     {"orderNumber": "P3", "advNo": "A2", "tradeType": "SELL", "asset": "USDT",
                      "fiat": "COP", "amount": "30", "totalPrice": "106500", "unitPrice": "3550",
                      "orderStatus": "CANCELLED", "createTime": a - 9 * DIA_MS, "commission": "0",
                      "counterPartNickName": "CompradorZ", "advertisementRole": "MAKER"}],
        }
        self.trades = {"BTCUSDT": [{"symbol": "BTCUSDT", "id": 1, "orderId": 10, "price": "60000",
                                    "qty": "0.001", "quoteQty": "60", "commission": "0.000001",
                                    "commissionAsset": "BTC", "time": a - 50 * DIA_MS,
                                    "isBuyer": True, "isMaker": False, "isBestMatch": True}]}
        self.convert = [{"quoteId": "q1", "orderId": 5, "orderStatus": "SUCCESS", "fromAsset": "USDT",
                         "fromAmount": "10", "toAsset": "BNB", "toAmount": "0.02", "ratio": "0.002",
                         "inverseRatio": "500", "createTime": a - 5 * DIA_MS}]
        self.pay = [{"orderType": "C2C", "transactionId": "pay1", "transactionTime": a - 3 * DIA_MS,
                     "amount": "-5", "currency": "USDT", "walletType": 1,
                     "receiverInfo": {"name": "Amigo", "type": "USER", "binanceId": 123456,
                                      "email": "amigo@example.com"}}]
        self.transferencias = {"MAIN_FUNDING": [{"asset": "USDT", "amount": "20", "type": "MAIN_FUNDING",
                                                 "status": "CONFIRMED", "tranId": 77,
                                                 "timestamp": a - 2 * DIA_MS}],
                               "FUNDING_MAIN": []}

    # ----------------------------------------------------------------- utilidades
    @staticmethod
    def _en(lista, clave, desde, hasta, conv=int):
        return [x for x in lista if desde <= conv(x[clave]) <= hasta]

    def _cuerpo(self, metodo: str, ruta: str, p: dict):
        if ruta == bp.RUTA_HORA:
            return {"serverTime": self.ahora}
        if ruta == bp.RUTA_RESTRICCIONES:
            return self.permisos
        if self.vacio:
            return {bp.RUTA_CUENTA: {"balances": []}, bp.RUTA_FONDOS: [], bp.RUTA_P2P: {
                "code": "000000", "data": [], "total": 0, "success": True},
                bp.RUTA_CONVERT: {"list": [], "moreData": False},
                bp.RUTA_PAY: {"code": "000000", "data": [], "success": True},
                bp.RUTA_TRANSFERENCIAS: {"total": 0}}.get(ruta, [])
        if ruta == bp.RUTA_CUENTA:
            return self.cuenta
        if ruta == bp.RUTA_FONDOS:
            assert metodo == "POST"
            return self.fondos
        ini, fin = int(p.get("startTime", p.get("startTimestamp", 0))), int(p.get("endTime", p.get(
            "endTimestamp", 2 ** 62)))
        if ruta in (bp.RUTA_DEPOSITOS, bp.RUTA_RETIROS):
            if fin - ini >= 90 * DIA_MS:
                raise ErrorConsulta(bp._mensaje_http(400, b'{"code":-1127,"msg":"More than 90 days"}'))
            if ruta == bp.RUTA_DEPOSITOS:
                filas = self._en(self.depositos, "insertTime", ini, fin)
            else:
                filas = [r for r in self.retiros
                         if ini <= int(datetime.strptime(r["applyTime"], "%Y-%m-%d %H:%M:%S").replace(
                             tzinfo=timezone.utc).timestamp() * 1000) <= fin]
            off, lim = int(p.get("offset", 0)), int(p.get("limit", 1000))
            return filas[off:off + lim]
        if ruta == bp.RUTA_P2P:
            if fin - ini > 30 * DIA_MS:
                raise ErrorConsulta(bp._mensaje_http(400, b'{"code":-1127,"msg":"More than 30 days"}'))
            filas = self._en(self.p2p[p["tradeType"]], "createTime", ini, fin)
            pag, n = int(p.get("page", 1)), int(p.get("rows", 100))
            return {"code": "000000", "message": "success", "data": filas[(pag - 1) * n:pag * n],
                    "total": len(filas), "success": True}
        if ruta == bp.RUTA_MIS_TRADES:
            simbolo = p["symbol"]
            if simbolo not in self.trades and not simbolo.startswith("BNB"):
                raise ErrorConsulta(bp._mensaje_http(400, b'{"code":-1121,"msg":"Invalid symbol."}'))
            desde = int(p.get("fromId", 0))
            return [t for t in self.trades.get(simbolo, []) if t["id"] >= desde][:int(p.get("limit", 500))]
        if ruta == bp.RUTA_CONVERT:
            return {"list": self._en(self.convert, "createTime", ini, fin), "startTime": ini,
                    "endTime": fin, "limit": 1000, "moreData": False}
        if ruta == bp.RUTA_PAY:
            return {"code": "000000", "message": "success", "success": True,
                    "data": self._en(self.pay, "transactionTime", ini, fin)}
        if ruta == bp.RUTA_DETALLE_P2P:
            numero = p.get("adOrderNo", "")
            todas = {o["orderNumber"]: o for lado in self.p2p.values() for o in lado}
            if numero not in todas:
                raise ErrorConsulta(bp._mensaje_http(400, b'{"code":-1102,"msg":"Illegal parameter."}'))
            o = todas[numero]
            # Peor caso: el detalle trae datos personales que la app NO debe guardar.
            return {"code": "000000", "success": True, "data": {
                "orderNumber": numero, "counterPartNickName": o.get("counterPartNickName"),
                "payMethods": [{"payMethodName": "Nequi", "payAccount": "3001112233", "realName": "NO_GUARDAR"}],
                "buyerRealName": "NO_GUARDAR", "email": "no_guardar@example.com", "phone": "3001112233"}}
        if ruta == bp.RUTA_TRANSFERENCIAS:
            filas = self._en(self.transferencias.get(p["type"], []), "timestamp", ini, fin)
            act, n = int(p.get("current", 1)), int(p.get("size", 10))
            trozo = filas[(act - 1) * n:act * n]
            return {"total": len(filas), "rows": trozo} if filas else {"total": 0}
        raise ErrorConsulta("HTTP 404: ruta desconocida en el simulador.")

    def __call__(self, url: str, cabeceras: dict, timeout: float, metodo: str = "GET") -> bytes:
        partes = urllib.parse.urlsplit(url)
        params = dict(urllib.parse.parse_qsl(partes.query))
        params.pop("signature", None)
        self.peticiones.append((metodo, partes.path, params))
        if self.fallar is not None and (self.rutas_falla is None or partes.path in self.rutas_falla):
            raise self.fallar
        return json.dumps(self._cuerpo(metodo, partes.path, params)).encode("utf-8")


#: Mercado P2P USDT/COP simulado (Nequi). Petición BUY → vendedores (adv SELL); SELL → compradores.
#: Incluye las trampas del informe: rango 409.000–409.001 y 57.500–58.000, precio anómalo, baja
#: liquidez, finalización baja y un anuncio que exige tener BTC.
_MERCADO = {
    "BUY": [  # (precio, mínimo, máximo, USDT, finalización, órdenes, buyerBtcPositionLimit)
        ("3496.00", 100000, 5000000, 900, 0.99, 800, None), ("3496.01", 100000, 3000000, 500, 0.98, 420, None),
        ("3496.03", 200000, 4000000, 1200, 0.99, 1500, None), ("3497.00", 100000, 2000000, 300, 0.97, 210, None),
        ("3497.50", 409000, 409001, 800, 0.99, 600, None), ("3498.00", 57500, 58000, 500, 0.99, 300, None),
        ("3479.00", 100000, 3000000, 400, 0.99, 900, None), ("3498.50", 100000, 3000000, 40, 0.99, 500, None),
        ("3499.00", 100000, 3000000, 700, 0.80, 300, None), ("3499.50", 100000, 3000000, 700, 0.99, 300, "0.01"),
        ("3500.00", 100000, 5000000, 2000, 0.99, 2500, None), ("3501.00", 100000, 5000000, 1500, 0.99, 1900, None),
    ],
    "SELL": [
        ("3457.82", 100000, 5000000, 900, 0.99, 700, None), ("3457.00", 100000, 3000000, 600, 0.98, 400, None),
        ("3455.00", 100000, 4000000, 800, 0.99, 900, None), ("3450.00", 100000, 2000000, 300, 0.97, 200, None),
    ],
}


def anuncios_p2p_simulados(trade_type: str) -> dict:
    """Respuesta con el formato real de ``adv/search`` (sin red) para el asistente P2P."""
    tipo_anunciante = {"BUY": "SELL", "SELL": "BUY"}[trade_type]
    data = []
    for i, (precio, minimo, maximo, usdt, fin, ordenes, btc) in enumerate(_MERCADO[trade_type]):
        data.append({
            "adv": {"advNo": f"{trade_type}{i}", "tradeType": tipo_anunciante, "asset": "USDT", "fiatUnit": "COP",
                    "price": precio, "minSingleTransAmount": str(minimo), "maxSingleTransAmount": str(maximo),
                    "dynamicMaxSingleTransAmount": str(maximo), "tradableQuantity": str(usdt),
                    "buyerBtcPositionLimit": btc, "buyerRegDaysLimit": None,
                    "tradeMethods": [{"identifier": "Nequi", "tradeMethodName": "Nequi"}]},
            "advertiser": {"nickName": f"Rival{trade_type[0]}{i + 1}", "monthOrderCount": ordenes,
                           "monthFinishRate": fin, "userType": "merchant", "registrationTime": None}})
    return {"code": "000000", "message": None, "data": data, "total": len(data), "success": True}
