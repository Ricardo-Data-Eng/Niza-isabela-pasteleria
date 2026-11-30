
"""
Verifica que un pago obtenido desde Mercado Pago
corresponda al pedido y al importe esperado.

No consulta APIs ni modifica bases de datos.
"""

from decimal import Decimal, InvalidOperation


def validar_pago_mp(
    pago_mp: dict,
    *,
    payment_id: str,
    pedido_id: str,
    total_pedido: Decimal,
) -> None:

    if not isinstance(pago_mp, dict):
        raise ValueError("Respuesta de Mercado Pago inválida")

    if str(pago_mp.get("id")) != str(payment_id):
        raise ValueError("El ID del pago no coincide")

    if str(pago_mp.get("external_reference")) != str(pedido_id):
        raise ValueError("El pago pertenece a otro pedido")

    if pago_mp.get("currency_id") != "MXN":
        raise ValueError("Moneda distinta de MXN")

    try:
        monto_mp = Decimal(
            str(pago_mp.get("transaction_amount"))
        )
        monto_esperado = Decimal(str(total_pedido))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Importe inválido") from None

    if not monto_mp.is_finite() or not monto_esperado.is_finite():
        raise ValueError("Importe no finito")

    if monto_esperado <= 0 or monto_mp != monto_esperado:
        raise ValueError("El importe no coincide con el pedido")
