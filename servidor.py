# Servidor web de la cerradura, hecho con FastAPI. Corre en su PROPIO PROCESO
# (lo lanza cerradura.py): si la web se cuelga o va lenta, la cerradura ni se entera.
#   También se puede arrancar solo:  python3 servidor.py
#   Desde el portátil:               http://grupo4.local:8000   (y http://grupo4.local:8000/docs)
#
# FastAPI atiende cada petición en un hilo de su "threadpool", y además hay un hilo
# (recoger_resultados) que va guardando lo que manda la auditoría. Como varios hilos
# leen y escriben 'estado_auditoria', lo protege un Lock.

import os
import sqlite3
import threading
import multiprocessing

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

import auditoria
import config

CARPETA = os.path.dirname(os.path.abspath(__file__))

# "spawn" crea el proceso de auditoría desde cero en vez de copiar este (fork).
# Copiar un proceso que ya tiene hilos en marcha, como este servidor, puede dejarlo bloqueado.
contexto = multiprocessing.get_context("spawn")

# El "tablón" con los resultados y la llave del tablón. Quien quiera leer o escribir en él
# coge antes la llave (with lock_auditoria) y la suelta al salir del with.
estado_auditoria = {"estado": "sin hacer", "filas": [], "error": None}
lock_auditoria = threading.Lock()

app = FastAPI(title="PulseLock")


# --- Camino de una auditoría ---
#   navegador pulsa el botón -> auditar() -> lanzar_auditoria() crea un PROCESO y un HILO
#   el proceso calcula (ejecutar_auditoria) y manda cada fila por la cola
#   el hilo (recoger_resultados) la saca de la cola y la apunta en el tablón
#   el navegador pregunta cada 2 s (ver_auditoria) y dibuja la tabla
def ejecutar_auditoria(cola, longitud):
    """Proceso de la auditoría. Dentro, Pool crea 1, 2 y 4 procesos más (auditoria.py)."""
    # Prioridad baja: mientras la auditoría ocupa los 4 núcleos, el sistema operativo
    # sigue atendiendo antes a la cerradura. Los procesos del Pool heredan esta prioridad.
    os.nice(10)
    try:
        for fila in auditoria.auditar(longitud):
            # A la web solo le decimos SI se ha encontrado, no cuál es: esta API la puede leer
            # cualquiera de la red, y la clave no debe salir de este proceso
            fila["encontrada"] = fila["encontrada"] is not None
            cola.put(("FILA", fila))
        cola.put(("FIN", None))
    except Exception as error:
        cola.put(("ERROR", str(error)))


def recoger_resultados(cola, proceso):
    """Hilo del servidor: espera los resultados del proceso de auditoría y los guarda."""
    while True:
        tipo, dato = cola.get()          # espera sin gastar CPU
        with lock_auditoria:
            if tipo == "FILA":
                estado_auditoria["filas"].append(dato)
                continue
            estado_auditoria["estado"] = "terminada" if tipo == "FIN" else "error"
            estado_auditoria["error"] = dato
        break
    proceso.join()                       # recogemos el proceso para que no quede "zombi"


def lanzar_auditoria():
    """Devuelve False si ya había una en marcha (dos a la vez se repartirían los núcleos)."""
    with lock_auditoria:
        if estado_auditoria["estado"] == "en curso":
            return False
        estado_auditoria.update(estado="en curso", filas=[], error=None)

    # Hace falta la Queue de multiprocessing: la normal vive en la memoria de un solo
    # proceso, y la auditoría está en otro.
    cola = contexto.Queue()              # cola de multiprocessing: sirve ENTRE procesos
    proceso = contexto.Process(target=ejecutar_auditoria, args=(cola, config.AUDITORIA_LONGITUD), name="auditoria")
    proceso.start()
    threading.Thread(target=recoger_resultados, args=(cola, proceso), daemon=True).start()
    return True


def leer_intentos(limite=20):
    # Cada petición abre su propia conexión: sqlite3 no deja compartirlas entre hilos.
    # mode=ro (solo lectura): quien escribe es el hilo de registro de la cerradura.
    try:
        conexion = sqlite3.connect(f"file:{os.path.join(CARPETA, config.FICHERO_BD)}?mode=ro", uri=True)
        filas = conexion.execute(
            "SELECT fecha, resultado, longitud FROM intentos ORDER BY id DESC LIMIT ?", (limite,)
        ).fetchall()
        conexion.close()
    except sqlite3.OperationalError:     # todavía no hay base de datos
        return []
    return [{"fecha": f, "resultado": r, "longitud": n} for f, r, n in filas]


# --- Direcciones de la web ---
# @app.get("/ruta") significa: cuando el navegador pida esa ruta, ejecuta esta función.
# GET es para pedir datos y POST para ordenar que se haga algo.
@app.get("/")
def pagina():
    return FileResponse(os.path.join(CARPETA, "web", "index.html"))


@app.get("/api/intentos")
def intentos():
    return leer_intentos()


@app.get("/api/auditoria")
def ver_auditoria():
    with lock_auditoria:
        # Copia hecha DENTRO del Lock: así nadie añade una fila mientras la mandamos
        copia = {**estado_auditoria, "filas": list(estado_auditoria["filas"])}
    copia["longitud"] = config.AUDITORIA_LONGITUD
    copia["nucleos"] = os.cpu_count()
    return copia


@app.post("/api/auditar", status_code=202)
def auditar():
    if not lanzar_auditoria():
        raise HTTPException(status_code=409, detail="Ya hay una auditoría en marcha")
    return {"ok": True}


def arrancar():
    print(f"   (web en http://grupo4.local:{config.PUERTO_WEB})")
    uvicorn.run(app, host="0.0.0.0", port=config.PUERTO_WEB, log_level="warning")


if __name__ == "__main__":
    arrancar()
