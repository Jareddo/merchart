import os
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = "HS256"
EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", 120))

if not SECRET_KEY:
    raise RuntimeError("Falta JWT_SECRET_KEY en el archivo .env")

# Habilita el botón 'Authorize' en Swagger UI apuntando a /auth/login
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def crear_token_acceso(datos_usuario: dict) -> str:
    payload = {
        "sub": str(datos_usuario["id_usuario"]),
        "nombre": datos_usuario["nombre_completo"],
        "rol": datos_usuario["rol"],
        "exp": datetime.now(timezone.utc) + timedelta(minutes=EXPIRE_MINUTES)
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def obtener_usuario_actual(token: str = Depends(oauth2_scheme)) -> dict:
    """Valida el JWT y extrae el id_usuario y rol real del solicitante."""
    credenciales_invalidas = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido o expirado. Inicia sesión nuevamente.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        id_usuario = payload.get("sub")
        rol = payload.get("rol")
        if id_usuario is None or rol is None:
            raise credenciales_invalidas
        return {"id_usuario": int(id_usuario), "nombre": payload.get("nombre"), "rol": rol}
    except jwt.PyJWTError:
        raise credenciales_invalidas

def requerir_administrador(usuario: dict = Depends(obtener_usuario_actual)) -> dict:
    """Bloquea el acceso si el usuario autenticado no es ADMINISTRADOR."""
    if usuario["rol"] != "ADMINISTRADOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: esta operación requiere permisos de ADMINISTRADOR."
        )
    return usuario