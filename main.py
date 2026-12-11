
import os
import json
from urllib.parse import quote
from fastapi import FastAPI, HTTPException, Depends, status, UploadFile, File, Form
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from logistica_router import router as logistica_router
from pydantic import BaseModel
from typing import Optional, Dict, Any, Literal
import psycopg2
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uuid
from pathlib import Path


from database import get_db_cursor
from auth import crear_token_acceso, obtener_usuario_actual, requerir_administrador

WHATSAPP_ADMIN = os.getenv("WHATSAPP_ADMIN_NUMBER", "59170000000")
PRECIO_BRIEF_BOB = float(os.getenv("PRECIO_BRIEF_BOB", 35.00))

def limpiar_error_db(e: psycopg2.Error) -> str:
    """Evita exponer código SQL, tablas o trazas internas (CONTEXT/DETAIL) al cliente."""
    print(f"[DB ERROR INTERNO] code={e.pgcode} | {e.pgerror or str(e)}")

    # P0001 = RAISE EXCEPTION controlado desde nuestros SPs/Funciones (solo mensaje principal)
    if e.pgcode == "P0001" and e.diag and e.diag.message_primary:
        return e.diag.message_primary

    mensajes_seguros = {
        "23505": "Este registro ya existe (correo o valor duplicado).",
        "23503": "No se pudo completar la operación por una referencia inválida.",
        "23514": "Alguno de los datos enviados no cumple con el formato permitido.",
        "23502": "Faltan datos obligatorios para completar la solicitud.",
    }
    return mensajes_seguros.get(
        e.pgcode,
        "No se pudo procesar la solicitud. Verifica los datos e intenta nuevamente."
    )

IMG_DIR = Path("static/img")
EXTENSIONES_PERMITIDAS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMG_BYTES = 5 * 1024 * 1024  # 5 MB

async def guardar_imagen_prenda(imagen: UploadFile) -> str:
    ext = Path(imagen.filename or "").suffix.lower()
    if ext not in EXTENSIONES_PERMITIDAS:
        raise HTTPException(
            status_code=400,
            detail="Formato de imagen no permitido. Usa JPG, PNG o WEBP."
        )

    contenido = await imagen.read()
    if len(contenido) > MAX_IMG_BYTES:
        raise HTTPException(
            status_code=400,
            detail="La imagen supera el tamaño máximo permitido de 5 MB."
        )

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    nombre_seguro = f"prenda_{uuid.uuid4().hex}{ext}"
    ruta_destino = IMG_DIR / nombre_seguro
    ruta_destino.write_bytes(contenido)
    return f"/static/img/{nombre_seguro}"

app = FastAPI(
    title="MerchArt API",
    description="API de Merchandising Personalizado y Briefs IA - Capa de presentación sobre PostgreSQL",
    version="2.0.0"
)

# Permitir que el frontend web (Paso 3) consulte la API local sin bloqueos del navegador
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Conectar el módulo de Investigación Operativa como "pieza de Lego"
app.include_router(logistica_router)

# Servir la interfaz web visual en http://127.0.0.1:8000/
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", include_in_schema=False)
def servir_frontend():
    return FileResponse("static/index.html")


@app.get("/artistas", tags=["Negocio 1: Briefs IA"])
def listar_artistas():
    """Lista los artistas/estéticas activos para el formulario de Briefs."""
    with get_db_cursor() as cursor:
        cursor.execute("""
            SELECT id_artista, nombre_artista, genero_categoria
            FROM artistas_generos
            WHERE activo = TRUE
            ORDER BY id_artista ASC;
        """)
        return {"artistas": cursor.fetchall()}

# --- Modelos de Entrada (DTOs) ---
class CrearUsuarioAdminDTO(BaseModel):
    nombre_completo: str
    email: str
    telefono: str
    password: str
    rol: Literal["ADMINISTRADOR", "TALLER", "CLIENTE"] = "ADMINISTRADOR"

class RegistroUsuarioDTO(BaseModel):
    nombre_completo: str
    email: str
    telefono: str
    password: str

class CrearPedidoPrendaDTO(BaseModel):
    # Nota de seguridad: id_usuario ya NO se recibe aquí; se extrae del token JWT
    id_prenda: int
    talla: str
    cantidad: int
    referencia_pago: Optional[str] = None

class SolicitarBriefDTO(BaseModel):
    id_artista: int
    descripcion_cliente: str

class LiberarBriefDTO(BaseModel):
    especificaciones_json: Dict[str, Any]

class ActualizarPagoDTO(BaseModel):
    nuevo_estado: str  # 'VERIFICADO', 'RECHAZADO'


# ============================================================================
# AUTENTICACIÓN Y USUARIOS
# ============================================================================

@app.post("/usuarios", status_code=status.HTTP_201_CREATED, tags=["Usuarios & Seguridad"])
def registrar_usuario(datos: RegistroUsuarioDTO):
    """Registra un usuario encriptando la contraseña dentro de PostgreSQL."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "SELECT fn_registrar_usuario(%s, %s, %s, %s, %s) AS id_usuario;",
                (datos.nombre_completo, datos.email, datos.telefono, datos.password, "CLIENTE")
            )
            resultado = cursor.fetchone()
            return {
                "mensaje": "Usuario registrado exitosamente con clave encriptada",
                "id_usuario": resultado["id_usuario"]
            }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.post("/auth/login", tags=["Usuarios & Seguridad"])
def iniciar_sesion(form_data: OAuth2PasswordRequestForm = Depends()):
    """
    Valida credenciales dentro de PostgreSQL mediante fn_autenticar_usuario.
    En Swagger, coloca tu email en el campo 'username'.
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id_usuario, nombre_completo, rol FROM fn_autenticar_usuario(%s, %s);",
            (form_data.username, form_data.password)
        )
        usuario = cursor.fetchone()

    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos."
        )

    token = crear_token_acceso(usuario)
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": usuario["nombre_completo"],
        "rol": usuario["rol"]
    }


# ============================================================================
# NEGOCIO 2: CATÁLOGO Y PEDIDOS DE PRENDAS FÍSICAS
# ============================================================================

@app.get("/catalogo", tags=["Negocio 2: Catálogo Físico"])
def listar_catalogo():
    """Endpoint público: consulta la vista de prendas disponibles."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM vista_catalogo_publico;")
        catalogo = cursor.fetchall()
        return {"total_items": len(catalogo), "catalogo": catalogo}

@app.post("/catalogo", status_code=status.HTTP_201_CREATED, tags=["Negocio 2: Catálogo Físico"])
async def crear_prenda(
    id_artista: int = Form(...),
    nombre_prenda: str = Form(...),
    tipo_prenda: str = Form(...),
    precio_base: float = Form(...),
    tiempo_estimado_dias: int = Form(7),
    imagen: Optional[UploadFile] = File(None),
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Sube imagen opcional a static/img/ y registra la prenda con sp_crear_prenda."""
    imagen_url = None
    if imagen and imagen.filename:
        imagen_url = await guardar_imagen_prenda(imagen)

    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_crear_prenda(%s, %s, %s, %s, %s, %s, NULL);",
                (id_artista, nombre_prenda, tipo_prenda, precio_base, tiempo_estimado_dias, imagen_url)
            )
            resultado = cursor.fetchone()
            return {
                "mensaje": f"Prenda '{nombre_prenda}' agregada al catálogo.",
                "id_prenda": resultado["p_id_prenda_creada"],
                "imagen_url": imagen_url
            }
    except psycopg2.Error as e:
        if imagen_url:
            archivo = Path(imagen_url.lstrip("/"))
            if archivo.exists():
                archivo.unlink()
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.patch("/catalogo/{id_prenda}/imagen", tags=["Negocio 2: Catálogo Físico"])
async def actualizar_imagen_prenda(
    id_prenda: int,
    imagen: UploadFile = File(...),
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Sube o reemplaza la foto de una prenda existente."""
    imagen_url = await guardar_imagen_prenda(imagen)
    try:
        with get_db_cursor() as cursor:
            cursor.execute("CALL sp_actualizar_imagen_prenda(%s, %s);", (id_prenda, imagen_url))
            return {
                "mensaje": f"Imagen de la prenda #{id_prenda} actualizada.",
                "imagen_url": imagen_url
            }
    except psycopg2.Error as e:
        archivo = Path(imagen_url.lstrip("/"))
        if archivo.exists():
            archivo.unlink()
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))    

@app.delete("/catalogo/{id_prenda}", tags=["Negocio 2: Catálogo Físico"])
def eliminar_prenda(
    id_prenda: int,
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Ejecuta sp_eliminar_prenda (eliminación física o baja lógica por excepción FK)."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_eliminar_prenda(%s, NULL);",
                (id_prenda,)
            )
            resultado = cursor.fetchone()
            return {
                "mensaje": resultado["p_mensaje_resultado"],
                "ejecutado_por": admin["nombre"]
            }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.post("/pedidos/prenda", status_code=status.HTTP_201_CREATED, tags=["Negocio 2: Catálogo Físico"])
def crear_pedido_prenda(
    pedido: CrearPedidoPrendaDTO,
    usuario_actual: dict = Depends(obtener_usuario_actual)
):
    """Requiere sesión iniciada. Ejecuta sp_crear_pedido_prenda y devuelve enlace de pago QR."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_crear_pedido_prenda(%s, %s, %s, %s, %s);",
                (usuario_actual["id_usuario"], pedido.id_prenda, pedido.talla, pedido.cantidad, pedido.referencia_pago)
            )
            cursor.execute(
                """
                SELECT p.id_pedido, p.total, pr.nombre_prenda
                FROM pedidos p
                JOIN detalle_pedidos dp ON p.id_pedido = dp.id_pedido
                JOIN prendas pr ON dp.id_prenda = pr.id_prenda
                WHERE p.id_usuario = %s
                ORDER BY p.id_pedido DESC
                LIMIT 1;
                """,
                (usuario_actual["id_usuario"],)
            )
            creado = cursor.fetchone()

        id_pedido = creado["id_pedido"]
        total_bob = float(creado["total"])
        nombre_prenda = creado["nombre_prenda"]
        mensaje_wa = (
            f"Hola MerchArt! Soy {usuario_actual['nombre']}. "
            f"Acabo de realizar el Pedido #{id_pedido}: {pedido.cantidad}x {nombre_prenda} "
            f"(Talla {pedido.talla}) por {total_bob:.2f} Bs. Te envío mi comprobante QR."
        )

        return {
            "mensaje": f"Pedido #{id_pedido} registrado en PostgreSQL.",
            "id_pedido": id_pedido,
            "nombre_prenda": nombre_prenda,
            "total_bob": total_bob,
            "whatsapp_pago_url": f"https://wa.me/{WHATSAPP_ADMIN}?text={quote(mensaje_wa)}"
        }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.get("/mis-pedidos", tags=["Negocio 2: Catálogo Físico"])
def listar_mis_pedidos(usuario_actual: dict = Depends(obtener_usuario_actual)):
    """Devuelve únicamente los pedidos del usuario autenticado (aislamiento por JWT)."""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT
                p.id_pedido,
                p.fecha_pedido,
                COALESCE(pr.nombre_prenda, 'Servicio Brief IA') AS item_solicitado,
                dp.talla,
                dp.cantidad,
                p.total,
                p.estado_pago,
                p.estado_produccion
            FROM pedidos p
            JOIN detalle_pedidos dp ON p.id_pedido = dp.id_pedido
            LEFT JOIN prendas pr ON dp.id_prenda = pr.id_prenda
            WHERE p.id_usuario = %s
            ORDER BY p.id_pedido DESC;
            """,
            (usuario_actual["id_usuario"],)
        )
        filas = cursor.fetchall()

    pedidos = []
    for f in filas:
        item = dict(f)
        if item["estado_pago"] != "VERIFICADO":
            msg = (
                f"Hola MerchArt! Soy {usuario_actual['nombre']}. "
                f"Te envío el comprobante QR de mi Pedido #{item['id_pedido']} "
                f"({item['item_solicitado']}) por {float(item['total']):.2f} Bs."
            )
            item["whatsapp_pago_url"] = f"https://wa.me/{WHATSAPP_ADMIN}?text={quote(msg)}"
        else:
            item["whatsapp_pago_url"] = None
        pedidos.append(item)

    return {"pedidos": pedidos}    


# ============================================================================
# NEGOCIO 1: BRIEF DE DISEÑO ON-DEMAND (FLUJO CON WHATSAPP Y CANDADO EN BD)
# ============================================================================

@app.post("/briefs/solicitar", status_code=status.HTTP_201_CREATED, tags=["Negocio 1: Briefs IA"])
def solicitar_brief(
    solicitud: SolicitarBriefDTO,
    usuario_actual: dict = Depends(obtener_usuario_actual)
):
    """
    Registra la idea del cliente en estado PENDIENTE_PAGO y devuelve el enlace
    directo a WhatsApp para enviar el comprobante QR.
    """
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_solicitar_brief(%s, %s, %s, %s, NULL, NULL);",
                (usuario_actual["id_usuario"], solicitud.id_artista, solicitud.descripcion_cliente, PRECIO_BRIEF_BOB)
            )
            resultado = cursor.fetchone()
            id_brief = resultado["p_id_brief_creado"]
            id_pedido = resultado["p_id_pedido_creado"]

        mensaje_wa = (
            f"Hola MerchArt! Soy {usuario_actual['nombre']}. "
            f"Acabo de solicitar el Brief #{id_brief} (Pedido #{id_pedido}) "
            f"por {PRECIO_BRIEF_BOB:.2f} Bs. Te paso mi comprobante QR para liberarlo."
        )
        link_whatsapp = f"https://wa.me/{WHATSAPP_ADMIN}?text={quote(mensaje_wa)}"

        return {
            "mensaje": "Solicitud de brief registrada. Completa el pago por WhatsApp para liberarlo.",
            "id_brief": id_brief,
            "id_pedido": id_pedido,
            "monto_bob": PRECIO_BRIEF_BOB,
            "whatsapp_pago_url": link_whatsapp
        }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.post("/briefs/{id_brief}/liberar", tags=["Negocio 1: Briefs IA"])
def liberar_brief_generado(
    id_brief: int,
    body: LiberarBriefDTO,
    admin: dict = Depends(requerir_administrador)
):
    """
    Solo ADMINISTRADOR. Invoca sp_guardar_brief_generado.
    PostgreSQL rechazará la operación si el pago del pedido aún no está VERIFICADO.
    """
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_guardar_brief_generado(%s, %s::jsonb);",
                (id_brief, json.dumps(body.especificaciones_json))
            )
            return {
                "mensaje": f"Brief #{id_brief} compilado y liberado exitosamente.",
                "autorizado_por": admin["nombre"]
            }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


# ============================================================================
# ADMINISTRACIÓN, REPORTES Y AUDITORÍA
# ============================================================================

@app.get("/pedidos/reporte", tags=["Administración & Auditoría"])
def obtener_reporte_pedidos(admin: dict = Depends(requerir_administrador)):
    """Solo ADMINISTRADOR. Consulta la vista consolidada de pedidos."""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM vista_reporte_pedidos;")
        reporte = cursor.fetchall()
        return {"pedidos": reporte}


@app.patch("/pedidos/{id_pedido}/estado-pago", tags=["Administración & Auditoría"])
def actualizar_estado_pago(
    id_pedido: int,
    body: ActualizarPagoDTO,
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Invoca sp_actualizar_estado_pago (PL/pgSQL + Trigger + EXCEPTION)."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_actualizar_estado_pago(%s, %s);",
                (id_pedido, body.nuevo_estado)
            )
            cursor.execute(
                "SELECT * FROM auditoria_pedidos WHERE id_pedido = %s ORDER BY fecha_modificacion DESC LIMIT 1;",
                (id_pedido,)
            )
            log = cursor.fetchone()

            return {
                "mensaje": "Estado de pago actualizado mediante sp_actualizar_estado_pago",
                "verificado_por": admin["nombre"],
                "auditoria_generada_por_trigger": log
            }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))


@app.post("/admin/usuarios", status_code=status.HTTP_201_CREATED, tags=["Administración & Auditoría"])
def crear_usuario_interno(
    datos: CrearUsuarioAdminDTO,
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Permite dar de alta cuentas ADMINISTRADOR, TALLER o CLIENTE."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "SELECT fn_registrar_usuario(%s, %s, %s, %s, %s) AS id_usuario;",
                (datos.nombre_completo, datos.email, datos.telefono, datos.password, datos.rol)
            )
            resultado = cursor.fetchone()
            return {
                "mensaje": f"Usuario creado con rol {datos.rol} por {admin['nombre']}.",
                "id_usuario": resultado["id_usuario"]
            }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=limpiar_error_db(e))