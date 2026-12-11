import os
import sys
import time
import shutil
import subprocess
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "merchart_db")
PG_USER = os.getenv("PG_SUPERUSER", "postgres")
PG_PASS = os.getenv("PG_SUPERPASSWORD", "").strip()
PG_BIN = os.getenv("PG_BIN_DIR", "").strip()
BACKUP_DIR = os.getenv("BACKUP_DIR", "backups")
MIRROR_DIR = os.getenv("BACKUP_MIRROR_DIR", "").strip()
MAX_BACKUPS = 20

#if not PG_PASS:
#   raise RuntimeError("Falta PG_SUPERPASSWORD en el archivo .env")


def exe_path(nombre: str) -> str:
    return os.path.join(PG_BIN, nombre) if PG_BIN else nombre


def ejecutar_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    archivo_dump = os.path.join(BACKUP_DIR, f"{DB_NAME}_{ts}.dump")
    archivo_ultimo = os.path.join(BACKUP_DIR, f"{DB_NAME}_ultimo.dump")
    archivo_roles = os.path.join(BACKUP_DIR, "roles_globales.sql")

    env = os.environ.copy()
    if PG_PASS:
        env["PGPASSWORD"] = PG_PASS

    # 1. Respaldo lógico completo en formato custom comprimido (-Fc)
    cmd_dump = [
        exe_path("pg_dump.exe"),
        "-h", DB_HOST,
        "-p", str(DB_PORT),
        "-U", PG_USER,
        "-F", "c",
        "-b",
        "-f", archivo_dump,
        DB_NAME
    ]
    res = subprocess.run(cmd_dump, env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[{ts}] ERROR en pg_dump: {res.stderr.strip()}")
        return False

    # 2. Respaldo de roles/usuarios RBAC del servidor (por si se borra un rol)
    cmd_roles = [
        exe_path("pg_dumpall.exe"),
        "-h", DB_HOST,
        "-p", str(DB_PORT),
        "-U", PG_USER,
        "--globals-only",
        "-f", archivo_roles
    ]
    subprocess.run(cmd_roles, env=env, capture_output=True, text=True)

    # 3. Actualizar copia fija "ultimo.dump" para recuperación instantánea
    shutil.copy2(archivo_dump, archivo_ultimo)

    # 4. Copia espejo externa (ej. OneDrive / USB) si está configurada
    if MIRROR_DIR:
        os.makedirs(MIRROR_DIR, exist_ok=True)
        shutil.copy2(archivo_dump, os.path.join(MIRROR_DIR, os.path.basename(archivo_dump)))
        shutil.copy2(archivo_ultimo, os.path.join(MIRROR_DIR, os.path.basename(archivo_ultimo)))

    # 5. Rotación: conservar solo los últimos MAX_BACKUPS archivos con timestamp
    dumps = sorted(
        f for f in os.listdir(BACKUP_DIR)
        if f.startswith(f"{DB_NAME}_") and f.endswith(".dump") and not f.endswith("_ultimo.dump")
    )
    while len(dumps) > MAX_BACKUPS:
        viejo = dumps.pop(0)
        os.remove(os.path.join(BACKUP_DIR, viejo))

    kb = os.path.getsize(archivo_dump) / 1024
    print(f"[{ts}] OK -> Backup guardado: {archivo_dump} ({kb:.1f} KB)")
    return True


if __name__ == "__main__":
    # Uso puntual (para Programador de Tareas de Windows): python backup_automatico.py --once
    if "--once" in sys.argv:
        ok = ejecutar_backup()
        sys.exit(0 if ok else 1)

    # Uso continuo automático durante la exposición (por defecto cada 5 minutos)
    intervalo_min = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    print(f"=== MONITOR DE BACKUP AUTOMÁTICO ({DB_NAME}) — Cada {intervalo_min} min ===")
    print("Presiona Ctrl+C para detener.\n")
    try:
        while True:
            ejecutar_backup()
            time.sleep(intervalo_min * 60)
    except KeyboardInterrupt:
        print("\nMonitor de backups detenido.")