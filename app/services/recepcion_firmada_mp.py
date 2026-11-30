"""Prototipo LOCAL para Checkout Pro / Preferences API.

NO registrar como ruta de FastAPI ni desplegar: maneja solo aprobaciones.
Requiere una instancia existente de app.utils.validacion_mp.firma_mp_valida.
"""

import json
from typing import Callable

from fastapi import HTTPException, Request

from ..utils.validacion_mp import firma_mp_valida

MAX_BODY_BYTES = 16 * 1024
RESULTADOS_RECONOCIDOS = {
    "APROBADO_APLICADO",
    "DUPLICADO",
    "DUPLICADO_HISTORICO",
    "REVISAR_SEGUNDO_PAGO",
}


async def extraer_payment_id_firmado(request: Request, secret: str) -> str:
    """Verifica la firma y la correspondencia consulta/cuerpo; no accede a DB/API."""
    if not secret:
        raise HTTPException(status_code=503, detail="Receptor firmado no configurado")

    # Para este prototipo aceptamos exclusivamente el evento de pago.
    params = request.query_params
    payment_id = params.get("data.id", "").strip()
    if params.get("type") != "payment" or not payment_id.isascii() or not payment_id.isdecimal():
        raise HTTPException(status_code=400, detail="Notificación de pago inválida")

    if len(payment_id) > 40:
        raise HTTPException(status_code=400, detail="Identificador inválido")

    if not firma_mp_valida(
        request.headers.get("x-signature"),
        request.headers.get("x-request-id"),
        payment_id,
        secret,
    ):
        raise HTTPException(status_code=401, detail="Firma de Webhook inválida")

    raw = await request.body()
    if not raw or len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=400, detail="Cuerpo ausente o excesivo")

    try:
        evento = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON de Webhook inválido") from None

    data = evento.get("data") if isinstance(evento, dict) else None
    if (
        not isinstance(evento, dict)
        or evento.get("type") != "payment"
        or not isinstance(data, dict)
        or str(data.get("id", "")) != payment_id
    ):
        raise HTTPException(status_code=400, detail="El cuerpo no coincide con la URL")

    return payment_id


async def procesar_webhook_firmado_local(
    request: Request,
    *,
    secret: str,
    consultar_pago: Callable[[str], dict],
    aplicar_aprobacion: Callable[[dict], str],
) -> dict:
    """Orquestación aislada, inyectando dependencias para pruebas sin red ni SQL.

    IMPORTANTE: Estados no aprobados se rechazan temporalmente con 503,
    pues falta su conciliación persistente. No montar en producción.
    """
    payment_id = await extraer_payment_id_firmado(request, secret)

    try:
        resultado = consultar_pago(payment_id)
    except Exception:
        raise HTTPException(status_code=502, detail="Consulta de pago no disponible") from None

    if not isinstance(resultado, dict) or resultado.get("status") != 200:
        raise HTTPException(status_code=502, detail="Mercado Pago no confirmó el pago")

    pago = resultado.get("response")
    if not isinstance(pago, dict) or str(pago.get("id", "")) != payment_id:
        raise HTTPException(status_code=502, detail="ID de respuesta no coincide")

    if pago.get("status") != "approved":
        # Evitar reconocer como 'procesado' un evento que aún no guardamos.
        raise HTTPException(status_code=503, detail="Estado pendiente de conciliación")

    # El servicio aplica_pago_aprobado() es responsable de volver a validar
    # pedido, monto, moneda e id y de efectuar la transacción serializada.
    try:
        decision = aplicar_aprobacion(pago)
    except Exception:
        raise HTTPException(status_code=503, detail="Error al registrar pago") from None

    if decision not in RESULTADOS_RECONOCIDOS:
        raise HTTPException(status_code=503, detail="Decisión de pago desconocida")

    return {"ok": True, "resultado": decision}
