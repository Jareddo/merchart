import os
from psycopg2 import pool
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager
from dotenv import load_dotenv

load_dotenv()

# Configuración con tu puerto portable 60085 y el usuario creado
DB_CONFIG = {
    "dbname": os.getenv("DB_NAME"), 
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT")) if os.getenv("DB_PORT") else 5432
}

if not all ([DB_CONFIG["dbname"], DB_CONFIG["user"], DB_CONFIG["password"], DB_CONFIG["host"]]):
        raise RuntimeError("Faltan variables de entorno para la conexion a la base de datos en el archivo .env")

# Pool de conexiones: mantiene entre 2 y 20 conexiones reutilizables abiertas
db_pool = pool.ThreadedConnectionPool(minconn=2, maxconn=20, **DB_CONFIG)

@contextmanager
def get_db_cursor():
    """Obtiene una conexión prestada del pool y la devuelve al terminar."""
    conn = db_pool.getconn()
    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        yield cursor
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        cursor.close()
        db_pool.putconn(conn)