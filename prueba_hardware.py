# Prueba cada pieza por separado, con el hardware conectado.
# Ejecútalo antes de cerradura.py para saber si cada cable está bien.
#   python3 prueba_hardware.py

import time

from gpiozero import LED, Button, Buzzer, OutputDevice

import config

alimentacion = None
if config.PIN_ALIMENTACION_EXTRA is not None:
    alimentacion = OutputDevice(config.PIN_ALIMENTACION_EXTRA, initial_value=True)
    time.sleep(0.1)

print("1) LEDs")
for nombre, pin in (("LED del botón 1", config.PIN_LED_OK), ("LED del botón 2", config.PIN_LED_ERROR)):
    led = LED(pin)
    print(f"   Encendiendo {nombre} (GPIO{pin}) 2 s...")
    led.on()
    time.sleep(2)
    led.close()

if config.PIN_ZUMBADOR is not None:
    print(f"\n2) Zumbador (GPIO{config.PIN_ZUMBADOR}): 3 pitidos")
    zumbador = Buzzer(config.PIN_ZUMBADOR)
    zumbador.beep(on_time=0.15, off_time=0.15, n=3, background=False)
    zumbador.close()

print("\n3) Botones")
pull_up = config.BOTONES_ACTIVOS_EN_BAJO
botones = {
    "botón 1 (Morse)": Button(config.PIN_BOTON_MORSE, pull_up=pull_up, bounce_time=None),
    "botón 2 (Enviar)": Button(config.PIN_BOTON_ENVIAR, pull_up=pull_up, bounce_time=None),
}
for nombre, boton in botones.items():
    if boton.is_pressed:
        # Sin tocar debería estar suelto: si sale pulsado, la polaridad está al revés
        print(f"   ¡OJO! {nombre} sale PULSADO sin tocarlo: revisa sus cables")
print("   Pulsa cada botón varias veces (15 s)...")
vistos = set()
anterior = {n: b.is_pressed for n, b in botones.items()}
fin = time.monotonic() + 15
while time.monotonic() < fin:
    for nombre, boton in botones.items():
        ahora = boton.is_pressed
        if ahora != anterior[nombre]:
            print(f"   {nombre}: {'PULSADO' if ahora else 'suelto'}")
            if ahora:
                vistos.add(nombre)
            anterior[nombre] = ahora
    time.sleep(0.01)
for boton in botones.values():
    boton.close()
for nombre in botones:
    print(f"   {nombre}: {'OK' if nombre in vistos else 'NO SE HA DETECTADO (revisa sus cables)'}")

if config.PIN_DISTANCIA is not None:
    from sensor_distancia import SensorDistancia

    print(f"\n4) Sensor de distancia (GPIO{config.PIN_DISTANCIA}): acerca y aleja la mano (10 s)")
    sensor = SensorDistancia(config.PIN_DISTANCIA)
    fin = time.monotonic() + 10
    while time.monotonic() < fin:
        d = sensor.medir()
        if d is None:
            print("   sin eco")
        else:
            marca = "  <- PRESENCIA" if d < config.DISTANCIA_PRESENCIA else ""
            print(f"   {d:6.1f} cm{marca}")
        time.sleep(0.3)
    sensor.close()

if alimentacion is not None:
    alimentacion.close()
print("\nFin de la prueba")
