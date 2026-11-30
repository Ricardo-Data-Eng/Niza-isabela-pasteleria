"""Associate verified preferences without overwriting history."""

from .conciliacion_preferencia_mp import identificador


def vincular_preferencia(intento, payment):
    preference_id = identificador(
        payment.get("_preference_id_verificado")
    )

    if not preference_id:
        return False

    actual = getattr(intento, "preference_id", None)

    if actual and str(actual) != preference_id:
        return False

    if actual == preference_id:
        return False

    intento.preference_id = preference_id
    return True
