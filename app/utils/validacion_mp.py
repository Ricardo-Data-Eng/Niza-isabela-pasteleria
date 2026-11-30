
"""
Validación de firmas de webhooks de Mercado Pago.
No realiza conexiones externas ni modifica la base de datos.
"""

import hashlib
import hmac


def firma_mp_valida(
    x_signature: str | None,
    x_request_id: str | None,
    data_id: str | None,
    secret: str | None,
) -> bool:

    if not all((x_signature, x_request_id, data_id, secret)):
        return False

    # Extraer ts y v1 del encabezado x-signature.
    partes = {}

    for elemento in x_signature.split(","):
        clave, separador, valor = elemento.strip().partition("=")
        if separador and clave not in partes:
            partes[clave] = valor.strip()

    ts = partes.get("ts")
    firma_recibida = partes.get("v1")

    if not ts or not firma_recibida:
        return False

    # Manifest utilizado por Mercado Pago.
    manifest = (
        f"id:{str(data_id).lower()};"
        f"request-id:{x_request_id};"
        f"ts:{ts};"
    )

    firma_calculada = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(
        firma_calculada,
        firma_recibida.lower()
    )
