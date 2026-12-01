"""
routers/pedidos.py
Endpoints de pedidos de catálogo fijo (pasteles ya definidos).
"""
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from .. import models, schemas, security
from ..database import get_db
from .cursos import calcular_precio_curso
from ..utils.correo import (
    enviar_correo,
    correo_confirmacion_pedido,
    correo_notificacion_nuevo_pedido,
    obtener_correo_notificaciones,
)

router = APIRouter(prefix="/api/pedidos", tags=["Pedidos"])


@router.post("/", response_model=schemas.PedidoOut)
def crear_pedido(
    datos: schemas.PedidoCreate,
    db: Session = Depends(get_db),
    usuario_actual: models.Usuario = Depends(security.get_current_user),
):
    """Requiere login — el pedido siempre se crea a nombre de quien tiene la sesión activa,
    nunca del usuario_id que venga en el body (evita que alguien haga pedidos a nombre de otro)."""

    # Los importes se obtienen desde Azure SQL, nunca del navegador.
    total = Decimal("0.00")
    items_validados = []

    if not datos.items and not datos.cursos:
        raise HTTPException(
            status_code=400,
            detail="El pedido debe contener al menos un artículo"
        )

    for item in datos.items:
        if item.cantidad <= 0:
            raise HTTPException(
                status_code=400,
                detail="La cantidad debe ser mayor que cero"
            )

        producto = db.query(models.Producto).filter(
            models.Producto.id == item.producto_id
        ).first()

        if not producto or not producto.activo:
            raise HTTPException(
                status_code=400,
                detail="Producto no disponible"
            )

        if producto.tipo != "fijo" or producto.agotado:
            raise HTTPException(
                status_code=400,
                detail="Este producto no admite compras actualmente"
            )

        if producto.precio_base is None or producto.precio_base <= 0:
            raise HTTPException(
                status_code=400,
                detail="El producto no tiene un precio válido"
            )

        if item.opcion_id:
            opcion = db.query(models.ProductoOpcion).filter(
                models.ProductoOpcion.id == item.opcion_id,
                models.ProductoOpcion.producto_id == producto.id,
                models.ProductoOpcion.tipo_opcion == "tamaño"
            ).first()

            if not opcion:
                raise HTTPException(
                    status_code=400,
                    detail="La opción no pertenece al producto"
                )

            # No cobrar extras hasta definir su regla comercial.
            if Decimal(str(opcion.precio_extra or 0)) != 0:
                raise HTTPException(
                    status_code=400,
                    detail="Esta opción requiere actualizar su precio"
                )

        precio_oficial = Decimal(str(producto.precio_base))

        total += precio_oficial * item.cantidad

        items_validados.append({
            "producto_id": producto.id,
            "opcion_id": item.opcion_id,
            "cantidad": item.cantidad,
            "precio_unitario": precio_oficial,
        })


    cursos_info = []
    for curso_id in datos.cursos:
        curso = db.query(models.Curso).filter(models.Curso.id == curso_id).first()
        if not curso:
            raise HTTPException(status_code=404, detail=f"Curso {curso_id} no encontrado")
        precio_curso = calcular_precio_curso(curso).precio_final
        total += Decimal(str(precio_curso))
        cursos_info.append((curso, precio_curso))

    pedido = models.Pedido(
        usuario_id=usuario_actual.id,
        sucursal_id=datos.sucursal_id,
        tipo_entrega=datos.tipo_entrega,
        direccion_id=datos.direccion_id,
        fecha_entrega=datos.fecha_entrega,
        estado="recibido",
        total=total,
    )
    db.add(pedido)
    db.flush()  # obtiene pedido.id antes del commit

    for item in items_validados:
        db.add(models.PedidoItem(
        pedido_id=pedido.id,
        producto_id=item["producto_id"],
        opcion_id=item["opcion_id"],
        cantidad=item["cantidad"],
        precio_unitario=item["precio_unitario"],
    ))

    for curso, precio_curso in cursos_info:
        db.add(models.CompraCurso(
            pedido_id=pedido.id,
            usuario_id=usuario_actual.id,
            curso_id=curso.id,
            monto=precio_curso,
            estado_pago="pendiente",
        ))

    db.commit()
    db.refresh(pedido)

    if usuario_actual.email:
        enviar_correo(
            destinatario=usuario_actual.email,
            asunto="Pedido registrado - Pendiente de pago | Niza Isabela",
            contenido_html=correo_confirmacion_pedido(
                nombre=usuario_actual.nombre,
                pedido_id=pedido.id,
                total=float(pedido.total),
                tipo_entrega=pedido.tipo_entrega,
            ),
        )

    correo_isabela = obtener_correo_notificaciones(db)
    if correo_isabela:
        enviar_correo(
            destinatario=correo_isabela,
            asunto="Nuevo pedido pendiente de pago | Niza Isabela",
            contenido_html=correo_notificacion_nuevo_pedido(
                nombre=usuario_actual.nombre,
                pedido_id=pedido.id,
                total=float(pedido.total),
                tipo_entrega=pedido.tipo_entrega,
            ),
        )

    # TODO (siguiente iteración): crear el registro en `pagos` y devolver
    # la URL de checkout de Mercado Pago (Preference API).
    return pedido


@router.get("/", response_model=List[schemas.PedidoOut])
def listar_pedidos(
    sucursal_id: Optional[str] = None,
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    _admin: models.Usuario = Depends(security.get_current_admin),
):
    """Solo admin — tabla de pedidos del panel, con filtros."""
    query = db.query(models.Pedido)
    if sucursal_id:
        query = query.filter(models.Pedido.sucursal_id == sucursal_id)
    if estado:
        query = query.filter(models.Pedido.estado == estado)
    return query.order_by(models.Pedido.created_at.desc()).all()


@router.get("/mis-pedidos", response_model=List[schemas.PedidoOut])
def mis_pedidos(
    db: Session = Depends(get_db),
    usuario_actual: models.Usuario = Depends(security.get_current_user),
):
    """Historial de pedidos del cliente logueado — para la sección 'Mi cuenta'."""
    return (
        db.query(models.Pedido)
        .filter(models.Pedido.usuario_id == usuario_actual.id)
        .order_by(models.Pedido.created_at.desc())
        .all()
    )

@router.get("/mis-pedidos/detalle")
def mis_pedidos_detalle(
    db: Session = Depends(get_db),
    usuario_actual: models.Usuario = Depends(security.get_current_user),
):
    """Versión enriquecida de 'mis pedidos' — incluye productos, cursos y sucursal,
    para mostrar el detalle completo en la sección 'Mis pedidos' de la cuenta del cliente."""
    pedidos = (
        db.query(models.Pedido)
        .filter(models.Pedido.usuario_id == usuario_actual.id)
        .order_by(models.Pedido.created_at.desc())
        .all()
    )

    resultado = []
    for p in pedidos:
        items = db.query(models.PedidoItem).filter(models.PedidoItem.pedido_id == p.id).all()
        productos_texto = []
        for item in items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
            if producto:
                productos_texto.append(f"{producto.nombre} x{item.cantidad}")

        compras_curso = db.query(models.CompraCurso).filter(models.CompraCurso.pedido_id == p.id).all()
        for compra in compras_curso:
            curso = db.query(models.Curso).filter(models.Curso.id == compra.curso_id).first()
            if curso:
                productos_texto.append(f"{curso.nombre} (curso)")

        sucursal = db.query(models.Sucursal).filter(models.Sucursal.id == p.sucursal_id).first() if p.sucursal_id else None

        resultado.append({
            "id": p.id,
            "estado": p.estado,
            "total": float(p.total),
            "tipo_entrega": p.tipo_entrega,
            "fecha_entrega": p.fecha_entrega,
            "sucursal_nombre": sucursal.nombre if sucursal else None,
            "productos": ", ".join(productos_texto) if productos_texto else "—",
            "created_at": p.created_at,
        })
    return resultado

@router.patch("/{pedido_id}/estado")
def actualizar_estado_pedido(
    pedido_id: str,
    nuevo_estado: str,
    db: Session = Depends(get_db),
    _admin: models.Usuario = Depends(security.get_current_admin),
):
    """Solo admin — cambiar el estado de producción de un pedido."""
    pedido = db.query(models.Pedido).filter(models.Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    if nuevo_estado not in ("recibido", "en_produccion", "listo", "entregado"):
        raise HTTPException(status_code=400, detail="Estado inválido")
    pedido.estado = nuevo_estado
    db.commit()
    return {"ok": True, "estado": nuevo_estado}

@router.get("/admin/completo", response_model=List[schemas.PedidoAdminOut])
def listar_pedidos_admin(
    sucursal_id: Optional[str] = None,
    estado: Optional[str] = None,
    db: Session = Depends(get_db),
    _admin: models.Usuario = Depends(security.get_current_admin),
):
    """Versión enriquecida para el panel admin: incluye nombre del cliente y productos."""
    query = db.query(models.Pedido)
    if sucursal_id:
        query = query.filter(models.Pedido.sucursal_id == sucursal_id)
    if estado:
        query = query.filter(models.Pedido.estado == estado)
    pedidos = query.order_by(models.Pedido.created_at.desc()).all()

    resultado = []
    for p in pedidos:
        usuario = db.query(models.Usuario).filter(models.Usuario.id == p.usuario_id).first() if p.usuario_id else None
        items = db.query(models.PedidoItem).filter(models.PedidoItem.pedido_id == p.id).all()
        nombres_productos = []
        for item in items:
            producto = db.query(models.Producto).filter(models.Producto.id == item.producto_id).first()
            if producto:
                nombres_productos.append(f"{producto.nombre} x{item.cantidad}")

        compras_curso = db.query(models.CompraCurso).filter(models.CompraCurso.pedido_id == p.id).all()
        for compra in compras_curso:
            curso = db.query(models.Curso).filter(models.Curso.id == compra.curso_id).first()
            if curso:
                nombres_productos.append(f"{curso.nombre} (curso)")

        if p.descripcion_manual:
            nombre_cliente = p.cliente_nombre_manual or "Cliente"
            telefono_cliente = p.cliente_telefono_manual
            productos_texto = p.descripcion_manual
        else:
            nombre_cliente = usuario.nombre if usuario else "Cliente desconocido"
            telefono_cliente = usuario.telefono if usuario else None
            productos_texto = ", ".join(nombres_productos) if nombres_productos else "—"

        resultado.append(schemas.PedidoAdminOut(
            id=p.id,
            cliente_nombre=nombre_cliente,
            cliente_telefono=telefono_cliente,
            productos=productos_texto,
            sucursal_id=p.sucursal_id,
            tipo_entrega=p.tipo_entrega,
            fecha_entrega=p.fecha_entrega,
            total=float(p.total),
            estado=p.estado,
            created_at=p.created_at,
        ))
    return resultado


@router.post("/admin/manual", response_model=schemas.PedidoAdminOut)
def crear_pedido_manual(
    datos: schemas.PedidoManualCreate,
    db: Session = Depends(get_db),
    _admin: models.Usuario = Depends(security.get_current_admin),
):
    """Solo admin — registra un pedido personalizado (transferencia manual),
    normalmente después de coordinar los detalles por WhatsApp vía cotización."""
    pedido = models.Pedido(
        usuario_id=None,
        sucursal_id=datos.sucursal_id,
        tipo_entrega=datos.tipo_entrega,
        fecha_entrega=datos.fecha_entrega,
        estado="recibido",
        total=datos.total,
        cliente_nombre_manual=datos.cliente_nombre,
        cliente_telefono_manual=datos.cliente_telefono,
        descripcion_manual=datos.descripcion,
    )
    db.add(pedido)
    db.commit()
    db.refresh(pedido)

    return schemas.PedidoAdminOut(
        id=pedido.id,
        cliente_nombre=pedido.cliente_nombre_manual,
        cliente_telefono=pedido.cliente_telefono_manual,
        productos=pedido.descripcion_manual,
        sucursal_id=pedido.sucursal_id,
        tipo_entrega=pedido.tipo_entrega,
        fecha_entrega=pedido.fecha_entrega,
        total=float(pedido.total),
        estado=pedido.estado,
        created_at=pedido.created_at,
    )