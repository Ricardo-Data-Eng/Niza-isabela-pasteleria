"""Conciliacion de preferencias mediante evidencia de Mercado Pago."""


def identificador(valor):
    if isinstance(valor, bool):
        return None
    if not isinstance(valor, (str, int)):
        return None
    valor = str(valor).strip()
    return valor if valor and len(valor) <= 150 else None


def resolver_preferencia(payment, consultar_orden):
    """Devuelve una preferencia verificada o None.

    No modifica pagos, pedidos ni bases de datos.
    La consulta externa se recibe como dependencia.
    """
    if not isinstance(payment, dict):
        raise ValueError("Pago invalido")

    payment_id = identificador(payment.get("id"))
    pedido_id = identificador(payment.get("external_reference"))

    if not payment_id or not pedido_id:
        raise ValueError("Identificadores invalidos")

    orden = payment.get("order")

    if not isinstance(orden, dict):
        return None

    if orden.get("type") != "mercadopago":
        return None

    orden_id = identificador(orden.get("id"))

    if not orden_id:
        return None

    respuesta = consultar_orden(orden_id)

    if not isinstance(respuesta, dict):
        raise ValueError("Respuesta de orden invalida")

    if respuesta.get("status") != 200:
        raise ValueError("Orden comercial no confirmada")

    datos = respuesta.get("response")

    if not isinstance(datos, dict):
        raise ValueError("Datos de orden invalidos")

    if identificador(datos.get("id")) != orden_id:
        raise ValueError("Orden comercial inconsistente")

    if identificador(datos.get("external_reference")) != pedido_id:
        raise ValueError("Orden pertenece a otro pedido")

    pagos = datos.get("payments")

    if not isinstance(pagos, list):
        raise ValueError("Lista de pagos invalida")

    if not any(
        isinstance(pago, dict)
        and identificador(pago.get("id")) == payment_id
        for pago in pagos
    ):
        raise ValueError("Pago no pertenece a la orden")

    return identificador(datos.get("preference_id"))
