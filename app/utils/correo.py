
"""
utils/correo.py
Servicio de correos transaccionales de Niza Isabela.
Proveedor: Resend.
"""

import os
import resend
from dotenv import load_dotenv

load_dotenv()

RESEND_API_KEY = os.getenv("RESEND_API_KEY")
RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL")
RESEND_FROM_NAME = os.getenv(
    "RESEND_FROM_NAME",
    "Niza Isabela Pastelería"
)


def enviar_correo(
    destinatario: str,
    asunto: str,
    contenido_html: str
) -> bool:
    """
    Envía correo mediante Resend.

    True: el proveedor aceptó la solicitud.
    False: hubo un fallo al intentar enviarla.

    La entrega final debe comprobarse por separado.
    """

    if not destinatario:
        print("[correo] Destinatario no proporcionado")
        return False

    if not RESEND_API_KEY or not RESEND_FROM_EMAIL:
        print("[correo] Configuración de Resend incompleta")
        return False

    try:
        resend.api_key = RESEND_API_KEY

        respuesta = resend.Emails.send({
            "from": (
                f"{RESEND_FROM_NAME} "
                f"<{RESEND_FROM_EMAIL}>"
            ),
            "to": [destinatario],
            "subject": asunto,
            "html": contenido_html,
        })

        email_id = (
            respuesta.get("id")
            if isinstance(respuesta, dict)
            else getattr(respuesta, "id", None)
        )

        if email_id:
            print("[correo] Solicitud aceptada por Resend")
            return True

        print("[correo] Resend no devolvió ID de correo")
        return False

    except Exception as error:
        print(
            "[correo] Error de envío:",
            type(error).__name__
        )
        return False



def _plantilla_base(titulo: str, cuerpo_html: str) -> str:
    """Envoltura visual compartida — paleta café/dorado de Niza Isabela."""
    return f"""
    <div style="font-family:Arial,sans-serif; max-width:520px; margin:0 auto; background:#FFFDEE; padding:32px; border-radius:8px;">
      <div style="text-align:center; margin-bottom:24px;">
        <span style="font-size:22px; font-weight:600; color:#2E2013;">Niza <span style="color:#8D582E;">Isabela</span></span>
      </div>
      <h2 style="color:#2E2013; font-size:20px; margin-bottom:16px;">{titulo}</h2>
      <div style="color:#4A3722; font-size:14px; line-height:1.7;">
        {cuerpo_html}
      </div>
      <p style="margin-top:28px; font-size:12px; color:#8A7860; text-align:center;">
        Niza Isabela Pastelería — Amecameca, México
      </p>
    </div>
    """


def correo_confirmacion_cotizacion(nombre: str, tamano: str, sabor: str, fecha_deseada: str) -> str:
    cuerpo = f"""
      <p>Hola {nombre},</p>
      <p>Recibimos tu solicitud de cotización para un pastel personalizado:</p>
      <ul>
        <li><b>Tamaño:</b> {tamano or '—'}</li>
        <li><b>Sabor:</b> {sabor or '—'}</li>
        <li><b>Fecha deseada:</b> {fecha_deseada}</li>
      </ul>
      <p>Nos pondremos en contacto contigo por WhatsApp para afinar los detalles y coordinar el pago.</p>
    """
    return _plantilla_base("¡Recibimos tu solicitud! 🎂", cuerpo)


def _entrega_pedido(tipo_entrega):
    if tipo_entrega == "digital":
        return "Curso digital"
    if tipo_entrega == "recoger":
        return "Recoger en sucursal"
    return "Entrega a domicilio"


def correo_confirmacion_pedido(nombre: str, pedido_id: str, total: float, tipo_entrega: str) -> str:
    from html import escape

    entrega = _entrega_pedido(tipo_entrega)
    nombre = escape(str(nombre))
    folio = escape(str(pedido_id)[:8])

    siguiente = (
        "Una vez confirmado tu pago, podrás acceder al contenido desde la sección Mis cursos."
        if tipo_entrega == "digital"
        else "Te avisaremos conforme avance tu pedido una vez confirmado el pago."
    )

    cuerpo = f"""
      <p>Hola {nombre},</p>
      <p>Tu pedido fue registrado correctamente.</p>
      <ul>
        <li><b>Pedido:</b> #{folio}</li>
        <li><b>Total pendiente:</b> ${total:.2f} MXN</li>
        <li><b>Entrega:</b> {entrega}</li>
        <li><b>Estado:</b> Pendiente de pago</li>
      </ul>
      <p>{siguiente}</p>
      <p>Gracias por elegir Niza Isabela.</p>
    """
    return _plantilla_base("¡Recibimos tu pedido!", cuerpo)



def correo_confirmacion_contacto(nombre: str) -> str:
    cuerpo = f"""
      <p>Hola {nombre},</p>
      <p>Recibimos tu mensaje y te responderemos lo antes posible.</p>
      <p>Gracias por escribirnos.</p>
    """
    return _plantilla_base("Recibimos tu mensaje ✉️", cuerpo)


def correo_notificacion_nueva_cotizacion(nombre: str, telefono: str, tamano: str, sabor: str, fecha_deseada: str) -> str:
    cuerpo = f"""
      <p>Se recibió una nueva solicitud de cotización:</p>
      <ul>
        <li><b>Cliente:</b> {nombre}</li>
        <li><b>Teléfono:</b> {telefono or '—'}</li>
        <li><b>Tamaño:</b> {tamano or '—'}</li>
        <li><b>Sabor:</b> {sabor or '—'}</li>
        <li><b>Fecha deseada:</b> {fecha_deseada}</li>
      </ul>
      <p>Revisa el panel admin para ver todos los detalles y contactar al cliente.</p>
    """
    return _plantilla_base("Nueva cotización recibida 📋", cuerpo)


def correo_notificacion_nuevo_pedido(nombre: str, pedido_id: str, total: float, tipo_entrega: str) -> str:
    from html import escape

    entrega = _entrega_pedido(tipo_entrega)
    nombre = escape(str(nombre))
    folio = escape(str(pedido_id)[:8])

    cuerpo = f"""
      <p>Se registró un nuevo pedido en la tienda:</p>
      <ul>
        <li><b>Cliente:</b> {nombre}</li>
        <li><b>Pedido:</b> #{folio}</li>
        <li><b>Total pendiente:</b> ${total:.2f} MXN</li>
        <li><b>Entrega:</b> {entrega}</li>
        <li><b>Estado:</b> Pendiente de pago</li>
      </ul>
      <p>Este pedido todavía no representa una venta confirmada.</p>
      <p>Verifica el estado del pago en el panel administrativo.</p>
    """
    return _plantilla_base("Nuevo pedido pendiente de pago", cuerpo)



def correo_notificacion_nueva_duda(nombre: str, correo: str, mensaje: str) -> str:
    cuerpo = f"""
      <p>Se recibió un nuevo mensaje de contacto:</p>
      <ul>
        <li><b>Nombre:</b> {nombre}</li>
        <li><b>Correo:</b> {correo}</li>
        <li><b>Mensaje:</b> "{mensaje}"</li>
      </ul>
      <p>Revisa el panel admin para marcarlo como leído.</p>
    """
    return _plantilla_base("Nuevo mensaje de contacto ✉️", cuerpo)


def obtener_correo_notificaciones(db) -> str | None:
    """Lee la clave 'correo_notificaciones' de la tabla configuracion."""
    from .. import models
    config = db.query(models.Configuracion).filter(
        models.Configuracion.clave == "correo_notificaciones"
    ).first()
    return config.valor if config and config.valor else None


def correo_reset_password(nombre: str, link_reset: str) -> str:
    cuerpo = f"""
      <p>Hola {nombre},</p>
      <p>Recibimos una solicitud para restablecer tu contraseña. Si fuiste tú, da clic en el siguiente botón:</p>
      <p style="margin:24px 0;">
        <a href="{link_reset}" style="background:#8D582E; color:#fff; padding:12px 24px; border-radius:6px; text-decoration:none; font-weight:600;">Crear nueva contraseña</a>
      </p>
      <p style="font-size:12px; color:#8A7860;">Este enlace expira en 1 hora. Si tú no solicitaste esto, puedes ignorar este correo — tu contraseña actual sigue siendo válida.</p>
    """
    return _plantilla_base("Restablece tu contraseña 🔑", cuerpo)