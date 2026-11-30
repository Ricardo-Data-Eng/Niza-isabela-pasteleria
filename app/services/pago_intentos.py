"""Servicio de aprobación de pagos (borrador para QA, NO conectar a PROD).

Se invoca solo después de recuperar el pago en la API de Mercado Pago.
No consulta Mercado Pago y no envía mensajes.
Requiere dbo.pago_intentos y sus índices.
"""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import models
from ..utils.validacion_pago_mp import validar_pago_mp
from ..utils.vinculacion_preferencia_mp import vincular_preferencia


def aplicar_pago_aprobado(db: Session, payment: dict) -> str:
    """Aplica una aprobación de modo transaccional o registra un segundo cargo.

    Un mismo Session debe ejecutar el bloqueo y todas las escrituras.
    No llamar a servicios externos mientras el bloqueo está activo.
    """
    if not isinstance(payment, dict) or payment.get("status") != "approved":
        raise ValueError("Solo se permiten pagos aprobados")

    payment_id = str(payment.get("id") or "").strip()
    pedido_id = str(payment.get("external_reference") or "").strip()
    if not payment_id or not pedido_id:
        raise ValueError("Pago sin identificadores")

    try:
        # SQL Server: serializa la aprobación de un mismo pedido.
        # El bloqueo se conserva hasta COMMIT o ROLLBACK.
        id_bloqueado = db.execute(
            text("""
                SELECT id
                  FROM dbo.pedidos WITH (UPDLOCK, HOLDLOCK)
                 WHERE id = TRY_CONVERT(uniqueidentifier, :pedido_id)
            """),
            {"pedido_id": pedido_id},
        ).scalar()
        if id_bloqueado is None:
            raise ValueError("Pedido no encontrado")

        pedido = db.query(models.Pedido).filter(
            models.Pedido.id == pedido_id
        ).first()
        pago = db.query(models.Pago).filter(
            models.Pago.pedido_id == pedido_id
        ).first()
        if pedido is None or pago is None:
            raise ValueError("No existe el pedido o su registro de pago")

        validar_pago_mp(
            payment,
            payment_id=payment_id,
            pedido_id=str(pedido.id),
            total_pedido=pedido.total,
        )

        intento = db.query(models.PagoIntento).filter(
            models.PagoIntento.payment_id == payment_id
        ).first()
        if intento is not None and str(intento.pedido_id) != str(pedido.id):
            raise ValueError("El payment_id ya pertenece a otro pedido")

        if intento is not None and intento.decision_interna in {
            "APROBADO_APLICADO", "REVISAR_SEGUNDO_PAGO"
        }:
            db.rollback()
            return "DUPLICADO"

        if pago.estado == "aprobado":
            if str(pago.referencia_externa) == payment_id:
                db.rollback()
                return "DUPLICADO_HISTORICO"

            if intento is None:
                intento = models.PagoIntento(
                    pedido_id=pedido.id,
                    payment_id=payment_id,
                )
                db.add(intento)
            intento.estado_mp = "approved"
            intento.decision_interna = "REVISAR_SEGUNDO_PAGO"
            vincular_preferencia(intento, payment)
            intento.monto = Decimal(str(payment["transaction_amount"]))
            intento.moneda = "MXN"
            db.commit()
            return "REVISAR_SEGUNDO_PAGO"

        if intento is None:
            intento = models.PagoIntento(
                pedido_id=pedido.id,
                payment_id=payment_id,
            )
            db.add(intento)
        intento.estado_mp = "approved"
        intento.decision_interna = "APROBADO_APLICADO"
        vincular_preferencia(intento, payment)
        intento.monto = Decimal(str(payment["transaction_amount"]))
        intento.moneda = "MXN"

        pago.estado = "aprobado"
        pago.referencia_externa = payment_id
        pedido.estado = (
            "entregado" if pedido.tipo_entrega == "digital"
            else "en_produccion"
        )
        compras = db.query(models.CompraCurso).filter(
            models.CompraCurso.pedido_id == pedido.id
        ).all()
        for compra in compras:
            compra.estado_pago = "aprobado"
            compra.referencia_externa = payment_id

        db.commit()
        return "APROBADO_APLICADO"
    except Exception:
        # Una colisión del índice también revierte todas las escrituras.
        # El webhook deberá reintentar/conciliar, nunca confirmar a ciegas.
        db.rollback()
        raise
