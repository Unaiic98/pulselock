# Guardar y comprobar la contraseña de la cerradura.
# La contraseña nunca se guarda tal cual: guardamos su "hash" junto con una "sal".

import hashlib
import hmac
import json
import os
import secrets
import threading

import config

# Lock para que dos hilos no lean y escriban el fichero de la clave a la vez
lock_fichero = threading.Lock()


# El hash es como una picadora de carne: de la clave sale el hash, pero del hash no se
# puede volver a la clave. Para comprobar un intento, lo picamos igual y comparamos.
# ITERACIONES repite el picado 100.000 veces: abrir la puerta apenas lo nota, pero quien
# quiera probar miles de claves paga ese tiempo en cada una.
def calcular_hash(clave, sal):
    return hashlib.pbkdf2_hmac("sha256", clave.encode(), sal, config.ITERACIONES)


# La sal es un trozo aleatorio que se mezcla con la clave. Con ella, dos cerraduras con la
# misma clave guardan hashes distintos y no sirven las tablas de hashes ya calculadas.
def guardar_clave(clave):
    sal = secrets.token_bytes(16)
    datos = {"sal": sal.hex(), "hash": calcular_hash(clave, sal).hex()}
    with lock_fichero:
        with open(config.FICHERO_CLAVE, "w") as f:
            json.dump(datos, f)


# La usan dos partes: la cerradura (cuando metes un código) y la auditoría (cuando ataca).
# El Lock solo cubre la lectura del fichero; el hash, que es lo lento, se calcula fuera
# para no hacer esperar a los demás.
def comprobar_clave(clave):
    with lock_fichero:
        with open(config.FICHERO_CLAVE) as f:
            datos = json.load(f)
    sal = bytes.fromhex(datos["sal"])
    esperado = bytes.fromhex(datos["hash"])
    # compare_digest tarda lo mismo acierte o falle: no se puede deducir la clave midiendo tiempos
    return hmac.compare_digest(calcular_hash(clave, sal), esperado)


def preparar_clave():
    # La primera vez que se ejecuta no existe el fichero: guardamos la clave inicial
    if not os.path.exists(config.FICHERO_CLAVE):
        guardar_clave(config.CLAVE_INICIAL)


if __name__ == "__main__":
    preparar_clave()
    print("..-. ->", comprobar_clave("..-."))
    print(".... ->", comprobar_clave("...."))
