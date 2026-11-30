
"""Decisiones de estado para notificaciones de Mercado Pago."""


def decidir_accion_pago(
    estado_actual: str,
    estado_mp: str,
    referencia_actual: str | None,
    payment_id: str,
) -> str:

    # Reembolsos y contracargos deben conciliarse por separado.
    if estado_mp in {"refunded", "charged_back"}:
        return "REVISAR_REVERSO"

    # Un pedido aprobado no debe volver a procesarse.
    if estado_actual == "aprobado":
        if estado_mp == "approved":
            if str(referencia_actual) == str(payment_id):
                return "DUPLICADO"
            return "REVISAR_POSIBLE_SEGUNDO_PAGO"

        return "IGNORAR_ESTADO_ANTERIOR"

    if estado_mp == "approved":
        return "APROBAR"

    if estado_mp in {"pending", "in_process"}:
        return "PENDIENTE"

    if estado_mp in {"rejected", "cancelled"}:
        return "RECHAZAR"

    return "IGNORAR_ESTADO_DESCONOCIDO"
