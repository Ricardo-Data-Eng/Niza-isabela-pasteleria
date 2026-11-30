"""
routers/pagos.py
Integración con Mercado Pago (Checkout Pro): creación de preferencias de pago
y webhook para recibir notificaciones de pago.
"""
import os
from dotenv import load_dotenv
load_dotenv()

import hashlib
import mercadopago
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from .. import models, security
from ..database import get_db, SessionLocal
from ..utils.validacion_pago_mp import validar_pago_mp
from ..utils.estados_pago_mp import decidir_accion_pago
from ..services.pago_intentos import aplicar_pago_aprobado
from .pagos_firmados_v2 import webhook_firmado_v2

router = APIRouter(prefix="/api/pagos", tags=["Pagos"])

sdk = mercadopago.SDK(os.getenv("MERCADOPAGO_ACCESS_TOKEN"))

# URL base del frontend, para las páginas de retorno tras el pago.
# En producción, cambiar por el dominio real (ej. https://nizaisabela.com)
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5500")


@router.post("/crear-preferencia/{pedido_id}")
def crear_preferencia(
    pedido_id: str,
    db: Session = Depends(get_db),
    usuario_actual: models.Usuario = Depends(security.get_current_user),
):
    pedido = db.query(models.Pedido).filter(models.Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if pedido.usuario_id != usuario_actual.id:
        raise HTTPException(status_code=403, detail="Este pedido no te pertenece")
        # No generar otro checkout para un pedido ya pagado.
    pago_existente = db.query(models.Pago).filter(
        models.Pago.pedido_id == pedido.id
    ).first()

    if pago_existente and pago_existente.estado == "aprobado":
        raise HTTPException(
            status_code=409,
            detail="Este pedido ya fue pagado"
        )

    items_pedido = db.query(models.PedidoItem).filter(models.PedidoItem.pedido_id == pedido.id).all()
    items_mp = []
    for item in items_pedido:
        producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
        items_mp.append({
            "title": producto.nombre if producto else "Producto",
            "quantity": item.cantidad,
            "unit_price": float(item.precio_unitario),
            "currency_id": "MXN",
        })

    compras_curso = db.query(models.CompraCurso).filter(models.CompraCurso.pedido_id == pedido.id).all()
    for compra in compras_curso:
        curso = db.query(models.Curso).filter(models.Curso.id == compra.curso_id).first()
        items_mp.append({
            "title": curso.nombre if curso else "Curso",
            "quantity": 1,
            "unit_price": float(compra.monto),
            "currency_id": "MXN",
        })

    preference_data = {
        "items": items_mp,
        "external_reference": pedido.id,
        "notification_url": os.getenv("MERCADOPAGO_WEBHOOK_URL"),
        "back_urls": {
            "success": f"{FRONTEND_URL}/pago-resultado.html",
            "failure": f"{FRONTEND_URL}/pago-resultado.html",
            "pending": f"{FRONTEND_URL}/pago-resultado.html",
        },
        "auto_return": "approved",
    }

    resultado = sdk.preference().create(preference_data)
    if resultado.get("status") not in (200, 201):
        raise HTTPException(
            status_code=502,
            detail="No fue posible crear la preferencia de pago"
        )

    preferencia = resultado.get("response") or {}

    if not preferencia.get("id") or not preferencia.get("init_point"):
        raise HTTPException(
            status_code=502,
            detail="Mercado Pago devolvió una preferencia incompleta"
        )


    # Mantener el registro resumen de pagos existente.
    if not pago_existente:
        db.add(models.Pago(
            pedido_id=pedido.id,
            proveedor="mercado_pago",
            monto=pedido.total,
            estado="pendiente",
            referencia_externa=preferencia["id"],
        ))

    # Registro V2: desactivado por defecto.
    # La tabla pago_intentos todavía existe únicamente en QA.
    registrar_intento_v2 = (
        os.getenv("MP_PAGO_INTENTOS_V2", "false")
        .strip()
        .lower() == "true"
    )

    if registrar_intento_v2:
        preference_id = str(preferencia["id"])

        clave = hashlib.sha256(
            f"preferencia:{preference_id}".encode("utf-8")
        ).hexdigest()

        db.add(models.PagoIntento(
            pedido_id=pedido.id,
            preference_id=preference_id,
            payment_id=None,
            clave_idempotencia=clave,
            estado_mp="iniciado",
            decision_interna="SIN_PROCESAR",
            monto=pedido.total,
            moneda="MXN",
        ))

    if not pago_existente or registrar_intento_v2:
        db.commit()


    return {"init_point": preferencia["init_point"], "preference_id": preferencia["id"]}


@router.post("/webhook")
async def webhook_mercadopago(request: Request):
    """
    Mercado Pago llama aquí cuando cambia el estado de un pago.
    Documentación: recibe ?type=payment&data.id={payment_id}
    """
    # En modo firmado, ninguna notificacion puede
    # utilizar el procesamiento convencional.
    # Si V2 rechaza la solicitud, no existe fallback.
    if (
        os.getenv("MP_WEBHOOK_FIRMADO_V2_ENABLED", "false")
        .strip()
        .lower() == "true"
    ):
        return await webhook_firmado_v2(request)

    # Mantener todas las operaciones SQL del Legacy
    # dentro del mismo hilo de trabajo.
    def ejecutar_legacy():
        db = SessionLocal()
        try:
            return procesar_webhook_legacy(request, db)
        finally:
            db.close()

    return await run_in_threadpool(ejecutar_legacy)


def procesar_webhook_legacy(request: Request, db: Session):
    params = request.query_params
    if params.get("type") != "payment":
        return {"ok": True}  # ignoramos otros tipos de notificación

    payment_id = params.get("data.id")
    if not payment_id:
        return {"ok": True}


    # Consultar el pago directamente en Mercado Pago.
    try:
        payment_info = sdk.payment().get(payment_id)
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="No fue posible consultar el pago"
        )

    if payment_info.get("status") != 200:
        raise HTTPException(
            status_code=502,
            detail="Mercado Pago no confirmó la consulta"
        )

    payment = payment_info.get("response")

    if not isinstance(payment, dict):
        raise HTTPException(
            status_code=502,
            detail="Respuesta de pago inválida"
        )

    pedido_id = payment.get("external_reference")
    estado_mp = payment.get("status")

    pedido = db.query(models.Pedido).filter(
        models.Pedido.id == pedido_id
    ).first()

    pago = db.query(models.Pago).filter(
        models.Pago.pedido_id == pedido_id
    ).first()

    # No modificar registros que no pertenezcan a un
    # pedido y pago reconocidos por nuestra plataforma.
    if not pedido or not pago:
        return {"ok": True}

    # Comprobar importe, moneda e identificadores.
    # Si falla, no se modifica ningún estado del pedido.
    try:
        validar_pago_mp(
            payment,
            payment_id=str(payment_id),
            pedido_id=str(pedido.id),
            total_pedido=pedido.total,
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Los datos del pago no coinciden con el pedido"
        )


    # Ruta V2: desactivada por defecto.
    # No habilitar en producción hasta migrar la BD
    # y configurar Webhooks firmados.
    pagos_v2_habilitados = (
        os.getenv("MP_PAGO_INTENTOS_V2", "false")
        .strip()
        .lower() == "true"
        and os.getenv("MP_LEGACY_TRANSACCIONAL_V2_ENABLED", "false")
        .strip()
        .lower() == "true"
    )

    if estado_mp == "approved" and pagos_v2_habilitados:
        try:
            resultado_v2 = aplicar_pago_aprobado(db, payment)
        except Exception:
            db.rollback()
            raise HTTPException(
                status_code=503,
                detail="No fue posible procesar el pago"
            )

        # La ruta nueva ya realizó la transacción.
        # No ejecutar el bloque legacy posteriormente.
        return {"ok": True}



    # Determinar si esta notificación puede modificar el pago.
    accion = decidir_accion_pago(
        estado_actual=pago.estado or "pendiente",
        estado_mp=estado_mp,
        referencia_actual=pago.referencia_externa,
        payment_id=str(payment_id),
    )

    # No volver a procesar un pago aprobado ni aplicar
    # notificaciones antiguas o estados desconocidos.
    if accion in {
        "DUPLICADO",
        "IGNORAR_ESTADO_ANTERIOR",
        "IGNORAR_ESTADO_DESCONOCIDO",
    }:
        return {"ok": True}

    # Los posibles segundos cobros y los reversos requieren
    # conciliación. No modificar pagos ni cursos automáticamente.
    if accion in {
        "REVISAR_REVERSO",
        "REVISAR_POSIBLE_SEGUNDO_PAGO",
    }:
        raise HTTPException(
            status_code=503,
            detail="Notificación pendiente de conciliación"
        )



    MAPEO_ESTADOS = {
        "approved": "aprobado",
        "pending": "pendiente",
        "in_process": "pendiente",
        "rejected": "rechazado",
        "cancelled": "rechazado",
        "refunded": "rechazado",
    }
    estado_traducido = MAPEO_ESTADOS.get(estado_mp, "pendiente")

    if pago:
        pago.estado = estado_traducido
        pago.referencia_externa = str(payment_id)

    if pedido and estado_mp == "approved":
        pedido.estado = "entregado" if pedido.tipo_entrega == "digital" else "en_produccion"

    if pedido:
        compras_curso = db.query(models.CompraCurso).filter(models.CompraCurso.pedido_id == pedido.id).all()
        for compra in compras_curso:
            compra.estado_pago = estado_traducido
            compra.referencia_externa = str(payment_id)

    db.commit()
    return {"ok": True}
