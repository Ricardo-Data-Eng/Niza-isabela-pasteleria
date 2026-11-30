"""Orquestador LOCAL de notificaciones firmadas de Mercado Pago.

NO registra rutas FastAPI ni consulta servicios externos por sí mismo.
El receptor comprueba firma/cuerpo, recupera el pago mediante una función
inyectada y envía su estado a UN solo servicio transaccional.

PENDIENTE: pruebas integradas reales, configuración de Webhooks, migración
productiva y registro persistente de incidentes/alertas. No desplegar aún.
"""

from typing import Callable

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .recepcion_firmada_mp import extraer_payment_id_firmado

_ESTADOS_NO_APROBADOS = {
    "pending", "in_process", "rejected", "cancelled", "canceled",
    "refunded", "charged_back",
}
_RESULTADOS_APROBADOS = {
    "APROBADO_APLICADO", "DUPLICADO", "DUPLICADO_HISTORICO",
    "REVISAR_SEGUNDO_PAGO",
}
_RESULTADOS_NO_APROBADOS = {
    "PENDIENTE_REGISTRADO", "RECHAZADO_REGISTRADO",
    "ESTADO_YA_REGISTRADO", "APROBACION_PREVIA_CONSERVADA",
    "REVERSO_YA_REGISTRADO", "REVISAR_REVERSO",
}


async def procesar_webhook_v2_local(
    request: Request,
    *,
    secret: str,
    consultar_pago: Callable[[str], dict],
    aplicar_aprobacion: Callable[[dict], str],
    registrar_no_aprobado: Callable[[dict], str],
) -> dict:
    """Enruta una notificación validada, sin configurar endpoint público.

    Dependencias inyectadas: las pruebas pueden usar mocks; cuando sea
    integrado, cada callback deberá validar importe/pedido y cerrar su
    propia transacción. No interpretar el 200 como acreditación financiera.
    """
    # HMAC, estructura, tipo y coincidencia URL/cuerpo ANTES de la consulta.
    payment_id = await extraer_payment_id_firmado(request, secret)

    try:
        resultado_mp = await run_in_threadpool(
            consultar_pago, payment_id
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="No se pudo consultar el pago") from exc

    if not isinstance(resultado_mp, dict) or resultado_mp.get("status") != 200:
        raise HTTPException(status_code=503, detail="Consulta de pago no confirmada")

    pago = resultado_mp.get("response")
    if not isinstance(pago, dict) or str(pago.get("id", "")) != payment_id:
        raise HTTPException(status_code=503, detail="ID de pago inconsistente")

    estado = pago.get("status")
    if estado == "approved":
        procesador = aplicar_aprobacion
        permitidas = _RESULTADOS_APROBADOS
    elif estado in _ESTADOS_NO_APROBADOS:
        procesador = registrar_no_aprobado
        permitidas = _RESULTADOS_NO_APROBADOS
    else:
        # No dar 200 a un evento que no sabemos persistir/conciliar.
        raise HTTPException(status_code=503, detail="Estado sin tratamiento")

    try:
        decision = await run_in_threadpool(
            procesador, pago
        )
    except Exception as exc:
        # Los servicios no deben confirmar la transacción si fallaron.
        raise HTTPException(status_code=503, detail="No se pudo registrar el evento") from exc

    if decision not in permitidas:
        raise HTTPException(status_code=503, detail="Decisión interna desconocida")

    return {"ok": True, "resultado": decision}
