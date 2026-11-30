"""Endpoint V2 firmado.

Desactivado por defecto mediante banderas.
Mantiene separado /api/pagos/webhook (legacy).
Requiere la tabla pago_intentos.
No activar en produccion sin autorizacion.
"""
import os
import logging

import mercadopago
from fastapi import APIRouter, HTTPException, Request

from ..database import SessionLocal
from ..utils.conciliacion_preferencia_mp import resolver_preferencia

logger = logging.getLogger(__name__)
from ..services.orquestador_webhook_mp import procesar_webhook_v2_local
from ..services.pago_intentos import aplicar_pago_aprobado
from ..services.estados_no_aprobados_mp import registrar_estado_no_aprobado

router = APIRouter(prefix="/api/pagos", tags=["Pagos V2"])


def _activa(nombre: str) -> bool:
    return os.getenv(nombre, "false").strip().lower() == "true"


@router.post("/webhook-firmado-v2")
async def webhook_firmado_v2(
    request: Request,
):
    # Dos controles independientes: evita activar esta ruta por error.
    if not (_activa("MP_WEBHOOK_FIRMADO_V2_ENABLED")
            and _activa("MP_PAGO_INTENTOS_V2")):
        raise HTTPException(status_code=503, detail="Webhook V2 deshabilitado")

    secret = os.getenv("MERCADOPAGO_WEBHOOK_SECRET", "").strip()
    access_token = os.getenv("MERCADOPAGO_ACCESS_TOKEN", "").strip()
    if not secret or not access_token:
        raise HTTPException(status_code=503, detail="Webhook V2 sin configuración")

    # Este callback NO se invoca antes de validar HMAC + estructura del evento.
    def consultar_pago(payment_id: str) -> dict:
        sdk = mercadopago.SDK(access_token)
        resultado = sdk.payment().get(payment_id)

        if not isinstance(resultado, dict):
            return resultado

        if resultado.get("status") != 200:
            return resultado

        pago = resultado.get("response")

        if not isinstance(pago, dict):
            return resultado

        if str(pago.get("id", "")) != payment_id:
            return resultado

        pago = dict(pago)

        # Never trust an internal field from an external response.
        pago.pop("_preference_id_verificado", None)

        try:
            preference_id = resolver_preferencia(
                pago,
                sdk.merchant_order().get,
            )
        except Exception:
            logger.warning(
                "MP_CONCILIACION_PREFERENCIA_PENDIENTE"
            )
        else:
            if preference_id:
                pago["_preference_id_verificado"] = preference_id

        return {**resultado, "response": pago}

    # La sesion solo se crea cuando el orquestador
    # ha validado la firma, el pago y su estado.
    def ejecutar_transaccion(servicio, pago):
        db = SessionLocal()
        try:
            return servicio(db, pago)
        finally:
            db.close()

    return await procesar_webhook_v2_local(
        request,
        secret=secret,
        consultar_pago=consultar_pago,
        aplicar_aprobacion=lambda pago: ejecutar_transaccion(
            aplicar_pago_aprobado, pago
        ),
        registrar_no_aprobado=lambda pago: ejecutar_transaccion(
            registrar_estado_no_aprobado, pago
        ),
    )
