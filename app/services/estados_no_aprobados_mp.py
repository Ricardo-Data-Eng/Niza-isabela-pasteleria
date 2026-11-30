"""Registro conservador de estados NO aprobados de Mercado Pago (borrador QA).

Requiere dbo.pago_intentos. Debe invocarse solo tras recuperar el pago
con credenciales autorizadas de Mercado Pago. No consulta redes ni envía correos.

NO registra un pago como aprobado ni modifica Pedido, Pago o CompraCurso.
Los reversos generan un incidente separado para no eliminar el marcador
APROBADO_APLICADO original (índice filtrado de una aprobación por pedido).
"""
import hashlib
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import models
from ..utils.validacion_pago_mp import validar_pago_mp
from ..utils.vinculacion_preferencia_mp import vincular_preferencia

_ESTADOS_PENDIENTES = {"pending", "in_process"}
_ESTADOS_RECHAZADOS = {"rejected", "cancelled", "canceled"}
_ESTADOS_REVERSO = {"refunded", "charged_back"}
_ESTADOS_ACEPTADOS = _ESTADOS_PENDIENTES | _ESTADOS_RECHAZADOS | _ESTADOS_REVERSO
_DECISIONES_FINALES = {"APROBADO_APLICADO", "REVISAR_SEGUNDO_PAGO"}


def registrar_estado_no_aprobado(db: Session, payment: dict) -> str:
    """Registra evidencia del intento sin habilitar ni quitar accesos.

    Ejecuta una transacción sobre el mismo Session. No llamarlo cuando
    haya una transacción externa que no deba cerrarse con commit/rollback.
    """
    if not isinstance(payment, dict):
        raise ValueError("Pago inválido")

    estado_mp = payment.get("status")
    if estado_mp not in _ESTADOS_ACEPTADOS:
        raise ValueError("Estado no aprobado no soportado")

    payment_id = str(payment.get("id") or "").strip()
    pedido_id = str(payment.get("external_reference") or "").strip()
    if not payment_id or not pedido_id or len(payment_id) > 150:
        raise ValueError("Identificadores inválidos")

    try:
        bloqueado = db.execute(
            text("""
                SELECT id FROM dbo.pedidos WITH (UPDLOCK, HOLDLOCK)
                 WHERE id = TRY_CONVERT(uniqueidentifier, :pedido_id)
            """),
            {"pedido_id": pedido_id},
        ).scalar()
        if bloqueado is None:
            raise ValueError("Pedido no encontrado")

        pedido = db.query(models.Pedido).filter(models.Pedido.id == pedido_id).first()
        pago = db.query(models.Pago).filter(models.Pago.pedido_id == pedido_id).first()
        if pedido is None or pago is None:
            raise ValueError("Pedido o pago inexistente")

        validar_pago_mp(
            payment,
            payment_id=payment_id,
            pedido_id=str(pedido.id),
            total_pedido=pedido.total,
        )

        if estado_mp in _ESTADOS_REVERSO:
            # Incidente independiente. Nunca quitar el registro de la
            # aprobación original ni borrar su clave de idempotencia.
            clave = hashlib.sha256(
                f"reverso:{payment_id}:{estado_mp}".encode("utf-8")
            ).hexdigest()
            incidente = db.query(models.PagoIntento).filter(
                models.PagoIntento.clave_idempotencia == clave
            ).first()
            if incidente is not None:
                if str(incidente.pedido_id) != str(pedido.id):
                    raise ValueError("Clave de reverso vinculada a otro pedido")
                db.rollback()
                return "REVERSO_YA_REGISTRADO"
            db.add(models.PagoIntento(
                pedido_id=pedido.id,
                payment_id=None,  # Reservado para el registro principal del cargo.
                clave_idempotencia=clave,
                estado_mp=estado_mp,
                decision_interna="REVISAR_REVERSO",
                monto=Decimal(str(payment["transaction_amount"])),
                moneda="MXN",
            ))
            db.commit()
            return "REVISAR_REVERSO"

        intento = db.query(models.PagoIntento).filter(
            models.PagoIntento.payment_id == payment_id
        ).first()
        if intento is not None:
            if str(intento.pedido_id) != str(pedido.id):
                raise ValueError("Pago ya vinculado a otro pedido")
            if intento.decision_interna in _DECISIONES_FINALES:
                db.rollback()
                return "APROBACION_PREVIA_CONSERVADA"
            if intento.estado_mp == estado_mp:
                db.rollback()
                return "ESTADO_YA_REGISTRADO"
        else:
            intento = models.PagoIntento(
                pedido_id=pedido.id,
                payment_id=payment_id,
            )
            db.add(intento)

        vincular_preferencia(intento, payment)
        intento.estado_mp = estado_mp
        intento.decision_interna = (
            "PENDIENTE_REGISTRADO"
            if estado_mp in _ESTADOS_PENDIENTES
            else "RECHAZADO_REGISTRADO"
        )
        intento.monto = Decimal(str(payment["transaction_amount"]))
        intento.moneda = "MXN"
        db.commit()
        return intento.decision_interna
    except Exception:
        db.rollback()
        raise
