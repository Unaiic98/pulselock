# Prueba la cerradura entera sin nada conectado: los pines son simulados (MockFactory)
# y el sensor de distancia es uno falso al que le decimos qué medir.
# Al final compara el registro con lo que tenía que pasar.
#   python3 prueba_sin_hardware.py

import os
import sqlite3
import time
from threading import Event, Thread

from gpiozero import Device
from gpiozero.pins.mock import MockFactory

import config

Device.pin_factory = MockFactory()

# Tiempos cortos y ficheros aparte, para no tocar la clave ni el registro de verdad
config.PIN_ZUMBADOR = config.PIN_ZUMBADOR or 24
config.ARRANCAR_WEB = False
config.TIEMPO_BLOQUEO = 6
config.TIEMPO_ALARMA = 6
config.TIEMPO_ACTIVA = 8
config.REPETIR_PRESENCIA = 1
config.PERIODO_SENSOR = 0.05
config.FICHERO_CLAVE = "prueba_clave.json"
config.FICHERO_BD = "prueba_registro.db"
config.FICHERO_ESTADO = "prueba_estado.json"


def borrar_ficheros():
    for fichero in (config.FICHERO_CLAVE, config.FICHERO_BD, config.FICHERO_ESTADO):
        if os.path.exists(fichero):
            os.remove(fichero)


borrar_ficheros()

import cerradura  # noqa: E402  (después de cambiar config)


class SensorFalso:
    def __init__(self):
        self.distancia = 200

    def medir(self):
        return self.distancia

    def close(self):
        pass


pin_morse = Device.pin_factory.pin(config.PIN_BOTON_MORSE)
pin_enviar = Device.pin_factory.pin(config.PIN_BOTON_ENVIAR)
pin_zumbador = Device.pin_factory.pin(config.PIN_ZUMBADOR)


def pulsar(pin, segundos):
    apretar, soltar = pin.drive_low, pin.drive_high
    if not config.BOTONES_ACTIVOS_EN_BAJO:
        apretar, soltar = soltar, apretar
    apretar()
    time.sleep(segundos)
    soltar()
    time.sleep(0.15)


def meter(codigo):
    for simbolo in codigo:
        pulsar(pin_morse, 0.6 if simbolo == "-" else 0.1)


def pitidos():
    # Cuántas veces se ha encendido el zumbador desde el principio
    return sum(1 for s in pin_zumbador.states if s.state)


sensor = SensorFalso()
terminar = Event()
programa = Thread(target=cerradura.main, kwargs={"sensor": sensor, "terminar": terminar})
programa.start()
time.sleep(0.5)

print("--- Dormida: la pulsación se ignora")
meter(".")
time.sleep(0.3)

print("--- Alguien se acerca y se queda delante más de TIEMPO_ACTIVA: no se duerme")
sensor.distancia = 30
time.sleep(config.TIEMPO_ACTIVA + 2)

print("--- Clave correcta con un rebote al final: se envía sola tras la pausa")
meter("..-.")
pulsar(pin_morse, 0.015)
time.sleep(config.PAUSA_FIN_CODIGO + 2.5)

print("--- Clave correcta, enviada con el botón 2 (sin esperar)")
meter("..-.")
pulsar(pin_enviar, 0.1)
time.sleep(2.5)

print("--- Mantener botón 2 borra lo metido")
meter("--")
pulsar(pin_enviar, 1.2)
time.sleep(0.5)

print("--- Tres fallos")
for malo in ("....", "-", ".-.-"):
    meter(malo)
    pulsar(pin_enviar, 0.1)
    time.sleep(1.3)

print("--- Bloqueada: se ignora, y mantener el botón 2 silencia la alarma")
meter(".")
pulsar(pin_enviar, 1.2)
time.sleep(0.3)
antes = pitidos()
time.sleep(1)
pitidos_tras_silenciar = pitidos() - antes
print(f"   pitidos durante el segundo tras silenciar: {pitidos_tras_silenciar}")
time.sleep(config.TIEMPO_BLOQUEO - 2)

print("--- Tras el bloqueo vuelve a abrir")
meter("..-.")
pulsar(pin_enviar, 0.1)
time.sleep(2.5)

terminar.set()
programa.join()

conexion = sqlite3.connect(config.FICHERO_BD)
registro = [r for (r,) in conexion.execute("SELECT resultado FROM intentos ORDER BY id")]
conexion.close()
borrar_ficheros()

esperado = ["PRESENCIA", "CORRECTO", "CORRECTO",
            "INCORRECTO", "INCORRECTO", "INCORRECTO", "BLOQUEO", "CORRECTO"]
print("\nRegistro:", registro)
if registro == esperado and pitidos_tras_silenciar == 0:
    print("TODO BIEN")
else:
    print("HAY ALGO MAL. Se esperaba:", esperado)
