import os
import sys
import subprocess
from dotenv import load_dotenv

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "merchart_db")
PG_USER = os.getenv("PG_SUPERUSER", "postgres")
PG_PASS = os.getenv("PG_SUPERPASSWORD", "").strip()
PG_BIN = os.getenv("PG_BIN_DIR", "").strip()
BACKUP_DIR = os.getenv("BACKUP_DIR", "backups")

#if not PG_PASS:
#  raise RuntimeError("Falta PG_SUPERPASSWORD en el archivo .env")


def exe_path(nombre: str) -> str:
    return os.path.join(PG_BIN, nombre) if PG_BIN else nombre


def restaurar():
    archivo_dump = os.path.join(BACKUP_DIR, f"{DB_NAME}_ultimo.dump")
    if not os.path.exists(archivo_dump):
        print(f"ERROR: No se encontró el archivo de respaldo {archivo_dump}")
        sys.exit(1)

    env = os.environ.copy()
    if PG_PASS:
        env["PGPASSWORD"] = PG_PASS

    print(f"1/4 Cerrando conexiones activas y recreando la base de datos '{DB_NAME}'...")
    sql_recrear = (
        f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        f"WHERE datname = '{DB_NAME}' AND pid <> pg_backend_pid(); "
        f"DROP DATABASE IF EXISTS {DB_NAME}; "
        f"CREATE DATABASE {DB_NAME};"
    )
    res_drop = subprocess.run(
        [exe_path("psql.exe"), "-h", DB_HOST, "-p", str(DB_PORT), "-U", PG_USER, "-d", "postgres", "-c", sql_recrear],
        env=env, capture_output=True, text=True
    )
    # Separar DROP y CREATE porque PostgreSQL no permite ambos dentro de un solo bloque implícito -c
    if res_drop.returncode != 0:
        for cmd_sql in [
            f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{DB_NAME}' AND pid <> pg_backend_pid();",
            f"DROP DATABASE IF EXISTS {DB_NAME};",
            f"CREATE DATABASE {DB_NAME};"
        ]:
            r = subprocess.run(
                [exe_path("psql.exe"), "-h", DB_HOST, "-p", str(DB_PORT), "-U", PG_USER, "-d", "postgres", "-c", cmd_sql],
                env=env, capture_output=True, text=True
            )
            if r.returncode != 0:
                print("ERROR recreando BD:", r.stderr.strip())
                sys.exit(1)

    print(f"2/4 Restaurando respaldo '{archivo_dump}' con pg_restore...")
    cmd_restore = [
        exe_path("pg_restore.exe"),
        "-h", DB_HOST,
        "-p", str(DB_PORT),
        "-U", PG_USER,
        "-d", DB_NAME,
        "--no-owner",
        archivo_dump
    ]
    res_restore = subprocess.run(cmd_restore, env=env, capture_output=True, text=True)
    if res_restore.returncode != 0 and res_restore.stderr.strip():
        print("Avisos de pg_restore:", res_restore.stderr.strip())

    print("3/4 Verificando integridad de tablas y registros recuperados...")
    sql_check = (
        "SELECT 'usuarios' AS tabla, COUNT(*) FROM usuarios "
        "UNION ALL SELECT 'prendas', COUNT(*) FROM prendas "
        "UNION ALL SELECT 'pedidos', COUNT(*) FROM pedidos "
        "UNION ALL SELECT 'auditoria_pedidos', COUNT(*) FROM auditoria_pedidos "
        "UNION ALL SELECT 'repartidores', COUNT(*) FROM repartidores;"
    )
    res_check = subprocess.run(
        [exe_path("psql.exe"), "-h", DB_HOST, "-p", str(DB_PORT), "-U", PG_USER, "-d", DB_NAME, "-c", sql_check],
        env=env, capture_output=True, text=True
    )
    print(res_check.stdout)
    print("4/4 RECUPERACIÓN COMPLETADA. Reinicia Uvicorn (Ctrl+C y vuelve a ejecutarlo) para renovar el pool de conexiones.")


if __name__ == "__main__":
    restaurar()