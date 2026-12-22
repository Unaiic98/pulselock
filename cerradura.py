# PulseLock: cerradura que se abre con una clave Morse metida con un botón.
#
# Hilos (todos esperan algo la mayor parte del tiempo, por eso son hilos y no procesos):
#   botón Morse, botón Enviar -> cola_eventos -> programa principal
#   sensor de presencia       -> cola_eventos
#   programa principal -> cola_leds, cola_zumbador, cola_registro
# Ningún hilo toca las variables de otro: solo se hablan por colas.
#
# Procesos: esta cerradura es uno; el servidor web (servidor.py) es otro, y la auditoría
# que se lanza desde la web crea los suyos.

import json
import os
import sqlite3
import time
from datetime import datetime
from multiprocessing import Process
from queue import Empty, Queue
from threading import Event, Thread

from gpiozero import LED, Button, Buzzer, OutputDevice

import clave
import config


# HILOS "boton_morse" y "boton_enviar"
# Es un portero que mira el timbre: cuando lo aprietan pone en marcha el cronómetro y cuando
# lo sueltan apunta el tiempo y lo echa al buzón (cola_eventos). No decide nada, solo avisa.
def vigilar_boton(nombre, boton, cola_eventos, terminar):
    """Mide cada pulsación y manda (nombre del botón, duración) al programa principal.
    La misma función sirve para los dos botones: cada uno corre en su propio hilo."""
    inicio = None
    while not terminar.wait(0.01):
        pulsado = boton.is_pressed
        if pulsado and inicio is None:
            inicio = time.monotonic()
            # Avisamos de que EMPIEZA una pulsación para que el programa principal pare el
            # reloj de "fin de código": si no, al mantener una raya se enviaría el código a medias
            cola_eventos.put((nombre + "_EMPIEZA", None))
        elif not pulsado and inicio is not None:
            duracion = time.monotonic() - inicio
            inicio = None
            if duracion >= config.PULSACION_MINIMA:
                cola_eventos.put((nombre, duracion))
            else:
                # Rebote del contacto: no cuenta como símbolo, pero hay que avisar de que se
                # ha soltado o el reloj de "fin de código" se quedaría parado para siempre
                cola_eventos.put((nombre + "_REBOTE", None))


# HILO "presencia"
# Otro portero que mira si hay alguien cerca. Pide 2 lecturas seguidas porque el sensor real
# da medidas falsas de vez en cuando.
def vigilar_presencia(sensor, cola_eventos, terminar):
    """Mide la distancia sin parar y avisa cuando alguien llega. Si se queda delante, repite
    el aviso cada REPETIR_PRESENCIA segundos (no en cada medida, para no llenar la cola)."""
    seguidas_cerca = 0
    ultimo_aviso = None
    sensor_falla = False
    while not terminar.wait(config.PERIODO_SENSOR):
        # Si una medida da error, la damos por perdida y seguimos: sin este try, un solo error
        # acabaría con el hilo y la cerradura se quedaría dormida para siempre
        try:
            distancia = sensor.medir()
            sensor_falla = False
        except Exception as error:
            distancia = None
            if not sensor_falla:         # avisamos una vez, no en cada medida
                print(f"Error del sensor de distancia: {error}")
            sensor_falla = True
        if distancia is None or distancia >= config.DISTANCIA_PRESENCIA:
            seguidas_cerca = 0
            ultimo_aviso = None
            continue
        seguidas_cerca += 1
        ahora = time.monotonic()
        toca_avisar = ultimo_aviso is None or ahora - ultimo_aviso >= config.REPETIR_PRESENCIA
        if seguidas_cerca >= config.LECTURAS_CONFIRMAR and toca_avisar:
            cola_eventos.put(("PRESENCIA", distancia))
            ultimo_aviso = ahora


# HILO "leds"
# Es un camarero que espera comandas en su cola y las sirve una a una. Va en su propio hilo
# porque ABRIR dura 2 s: si lo hiciera el programa principal, en esos 2 s no leería botones.
def controlar_leds(led_ok, led_error, cola_leds, terminar):
    while True:
        orden = cola_leds.get()          # espera sin gastar CPU
        if orden is None:
            break

        if orden == "PULSO":
            led_ok.on()
            terminar.wait(0.08)
            led_ok.off()
        elif orden == "DESPIERTA":       # los dos a la vez: "te he visto"
            led_ok.on()
            led_error.on()
            terminar.wait(0.3)
            led_ok.off()
            led_error.off()
        elif orden == "ABRIR":
            led_ok.on()
            terminar.wait(2)
            led_ok.off()
        elif orden in ("FALLO", "BORRAR"):
            led_error.on()
            terminar.wait(1 if orden == "FALLO" else 0.2)
            led_error.off()
        elif orden == "BLOQUEO":         # parpadean alternados mientras dure el bloqueo
            led_ok.on()
            fin = time.monotonic() + config.TIEMPO_BLOQUEO
            while time.monotonic() < fin and not terminar.is_set():
                led_ok.toggle()
                led_error.toggle()
                terminar.wait(0.25)
            led_ok.off()
            led_error.off()


def pitar(zumbador, segundos, terminar):
    zumbador.on()
    terminar.wait(segundos)              # wait y no sleep: si cerramos el programa, corta al momento
    zumbador.off()


# HILO "zumbador"
# Igual que los LEDs, pero separado: el bloqueo son 30 s de luces y 10 s de alarma A LA VEZ,
# y un solo hilo tendría que hacer primero una cosa y luego la otra.
def controlar_zumbador(zumbador, cola_zumbador, silenciar, terminar):
    """Hilo propio para el sonido: la alarma dura varios segundos y así no retrasa los LEDs."""
    while True:
        orden = cola_zumbador.get()
        if orden is None:
            break

        if orden == "PULSO":
            pitar(zumbador, 0.03, terminar)
        elif orden == "DESPIERTA":
            pitar(zumbador, 0.08, terminar)
        elif orden == "BORRAR":
            for _ in range(3):
                pitar(zumbador, 0.03, terminar)
                terminar.wait(0.05)
        elif orden == "ABRIR":
            for _ in range(2):
                pitar(zumbador, 0.1, terminar)
                terminar.wait(0.08)
        elif orden == "FALLO":
            pitar(zumbador, 0.6, terminar)
        elif orden == "BLOQUEO":
            # 'silenciar' es un Event que activa el programa principal si mantienes el botón 2
            fin = time.monotonic() + config.TIEMPO_ALARMA
            while time.monotonic() < fin and not silenciar.is_set() and not terminar.is_set():
                pitar(zumbador, 0.2, terminar)
                terminar.wait(0.2)


# HILO "registro"
# Es el secretario: el único que escribe en la base de datos. Guarda la longitud y no el
# código, para que quien robe registro.db no vea la clave.
def guardar_intentos(cola_registro):
    """Guarda en SQLite cada evento. Escribir en la SD es lento: por eso va en su propio hilo."""
    conexion = sqlite3.connect(config.FICHERO_BD)   # la conexión se crea DENTRO del hilo que la usa
    conexion.execute("""
        CREATE TABLE IF NOT EXISTS intentos (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha     TEXT NOT NULL,
            resultado TEXT NOT NULL,
            longitud  INTEGER NOT NULL
        )
    """)
    conexion.commit()

    while True:
        intento = cola_registro.get()
        if intento is None:
            break
        resultado, longitud = intento
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conexion.execute(
            "INSERT INTO intentos (fecha, resultado, longitud) VALUES (?, ?, ?)",   # ? evita inyección SQL
            (fecha, resultado, longitud),
        )
        conexion.commit()                # en cada evento, para no perder nada si se va la luz
        print(f"   (guardado: {fecha} {resultado})")

    conexion.close()


# Los fallos y el bloqueo se guardan en un fichero. Si solo estuvieran en memoria, bastaría con
# desenchufar la Pi para quitar el bloqueo. Solo lo usa el programa principal: no necesita Lock.
def guardar_estado(fallos, bloqueada):
    # Escribimos en un fichero temporal y luego lo cambiamos por el bueno: si se va la luz a
    # mitad, queda el estado anterior entero y no uno a medias
    temporal = config.FICHERO_ESTADO + ".tmp"
    with open(temporal, "w") as f:
        json.dump({"fallos": fallos, "bloqueada": bloqueada}, f)
        f.flush()
        os.fsync(f.fileno())             # obliga a escribir en la SD ahora, no dentro de un rato
    os.replace(temporal, config.FICHERO_ESTADO)


def leer_estado():
    """Devuelve (fallos, bloqueada) tal como estaban al apagar."""
    if not os.path.exists(config.FICHERO_ESTADO):
        return 0, False                  # primera vez que se ejecuta
    try:
        with open(config.FICHERO_ESTADO) as f:
            datos = json.load(f)
        return int(datos["fallos"]), bool(datos["bloqueada"])
    except (ValueError, KeyError, TypeError):
        return 0, True                   # fichero estropeado: ante la duda, bloqueada


# No es un hilo: la llama el programa principal cuando el código está completo.
# Tres finales posibles: acierto, fallo, o tercer fallo y bloqueo.
def evaluar_codigo(codigo, fallos, avisar, cola_registro, silenciar):
    """Comprueba el código. Devuelve (fallos, bloqueada_hasta)."""
    if clave.comprobar_clave(codigo):
        guardar_estado(0, False)
        print(f"[{codigo}] CORRECTO: abierta")
        avisar("ABRIR")
        cola_registro.put(("CORRECTO", len(codigo)))
        return 0, 0

    fallos += 1
    bloquear = fallos >= config.MAX_FALLOS
    guardar_estado(0 if bloquear else fallos, bloquear)   # antes de avisar, por si la apagan justo ahora
    print(f"[{codigo}] INCORRECTO ({fallos}/{config.MAX_FALLOS})")
    cola_registro.put(("INCORRECTO", len(codigo)))
    if not bloquear:
        avisar("FALLO")
        return fallos, 0

    print(f"BLOQUEADA durante {config.TIEMPO_BLOQUEO} s")
    silenciar.clear()                    # la alarma nueva tiene que sonar aunque la anterior se silenciara
    avisar("BLOQUEO")
    cola_registro.put(("BLOQUEO", 0))
    return 0, time.monotonic() + config.TIEMPO_BLOQUEO


def arrancar_web():
    """Es lo que ejecuta el proceso del servidor web. El import va aquí dentro: si FastAPI
    no está instalado, solo falla este proceso y la cerradura sigue funcionando."""
    try:
        import servidor
    except ImportError:
        print("   (web desactivada: instala FastAPI con  sudo apt install python3-fastapi python3-uvicorn)")
        return
    servidor.arrancar()


# PROGRAMA PRINCIPAL: el jefe. Es el único que decide. Tiene cuatro partes:
#   1) arranca la web en otro proceso
#   2) prepara los pines y los hilos
#   3) bucle: saca un aviso de cola_eventos, decide y manda órdenes a las otras colas
#   4) al salir, para los hilos y cierra los pines
def main(sensor=None, terminar=None):
    """'sensor' y 'terminar' solo se pasan desde prueba_sin_hardware.py."""
    clave.preparar_clave()
    terminar = terminar or Event()
    silenciar = Event()

    # Una cola de entrada, donde escriben los botones y el sensor, y tres de salida.
    # Queue ya lleva su propio Lock por dentro: varios hilos pueden usarla sin pisarse.
    cola_eventos = Queue()
    cola_leds = Queue()
    cola_zumbador = Queue()
    cola_registro = Queue()

    # Todo lo que hay que cerrar al salir. Empieza vacío para que el 'finally' sepa qué llegó a
    # crearse: si falla un pin o el sensor al arrancar, también se cierra lo demás y la web
    servidor_web = None
    boton_morse = boton_enviar = led_ok = led_error = zumbador = alimentacion = None
    hilos = []

    try:
        # --- 1) La web, en otro proceso ---
        # El servidor web va en un proceso aparte y se crea ANTES que los pines, para que el
        # proceso hijo no herede los dispositivos GPIO de la cerradura.
        if config.ARRANCAR_WEB:
            servidor_web = Process(target=arrancar_web, name="servidor_web")
            servidor_web.start()

        # --- 2) Pines e hilos ---
        if config.PIN_ALIMENTACION_EXTRA is not None:
            alimentacion = OutputDevice(config.PIN_ALIMENTACION_EXTRA, initial_value=True)
            time.sleep(0.1)                  # damos tiempo al módulo a encenderse antes de leer su botón

        pull_up = config.BOTONES_ACTIVOS_EN_BAJO
        boton_morse = Button(config.PIN_BOTON_MORSE, pull_up=pull_up, bounce_time=None)
        boton_enviar = Button(config.PIN_BOTON_ENVIAR, pull_up=pull_up, bounce_time=None)
        led_ok = LED(config.PIN_LED_OK)
        led_error = LED(config.PIN_LED_ERROR)
        zumbador = Buzzer(config.PIN_ZUMBADOR) if config.PIN_ZUMBADOR is not None else None
        if sensor is None and config.PIN_DISTANCIA is not None:
            from sensor_distancia import SensorDistancia   # solo se importa si hay sensor (usa lgpio)
            sensor = SensorDistancia(config.PIN_DISTANCIA)

        hilos = [
            Thread(target=vigilar_boton, args=("MORSE", boton_morse, cola_eventos, terminar), name="boton_morse"),
            Thread(target=vigilar_boton, args=("ENVIAR", boton_enviar, cola_eventos, terminar), name="boton_enviar"),
            Thread(target=controlar_leds, args=(led_ok, led_error, cola_leds, terminar), name="leds"),
            Thread(target=guardar_intentos, args=(cola_registro,), name="registro"),
        ]
        colas_aviso = [cola_leds]
        if zumbador is not None:
            hilos.append(Thread(target=controlar_zumbador, args=(zumbador, cola_zumbador, silenciar, terminar), name="zumbador"))
            colas_aviso.append(cola_zumbador)
        if sensor is not None:
            hilos.append(Thread(target=vigilar_presencia, args=(sensor, cola_eventos, terminar), name="presencia"))
        for hilo in hilos:
            hilo.start()

        def avisar(orden):
            # La misma orden va a LEDs y zumbador; cada hilo la ejecuta a su ritmo y en paralelo
            for cola in colas_aviso:
                cola.put(orden)

        # Estado de la cerradura. Solo lo toca el programa principal, por eso no necesita Lock.
        codigo = ""
        fallos, bloqueada = leer_estado()
        bloqueada_hasta = 0
        if bloqueada:
            # Se apagó estando bloqueada: el bloqueo empieza otra vez entero. No sabemos cuánto
            # quedaba, porque el reloj monotonic vuelve a empezar al reiniciar la Pi
            print(f"Se apagó bloqueada: BLOQUEADA durante {config.TIEMPO_BLOQUEO} s")
            guardar_estado(0, True)
            avisar("BLOQUEO")
            bloqueada_hasta = time.monotonic() + config.TIEMPO_BLOQUEO
        ultima_pulsacion = 0
        pulsando = False         # True mientras haya un botón apretado
        # Sin sensor, la cerradura está siempre despierta
        activa_hasta = 0 if sensor is not None else float("inf")

        print(f"Cerradura lista con {len(hilos)} hilos"
              + (" y la web en otro proceso. " if servidor_web else ". ")
              + ("Acércate al sensor para despertarla." if sensor else "Mete la clave.")
              + " (Ctrl+C para salir)")
        # --- 3) Bucle principal ---
        while not terminar.is_set():
            if bloqueada_hasta and time.monotonic() >= bloqueada_hasta:
                bloqueada_hasta = 0          # se acabó el bloqueo: lo apuntamos también en el fichero
                guardar_estado(fallos, False)

            # Con un código a medias y el botón suelto, esperamos solo hasta que toque enviarlo.
            # Si no, esperamos 1 s como mucho para poder ver 'terminar'.
            if codigo and not pulsando:
                espera = max(0, ultima_pulsacion + config.PAUSA_FIN_CODIGO - time.monotonic())
            else:
                espera = 1
            try:
                tipo, valor = cola_eventos.get(timeout=espera)
            except Empty:
                fin_codigo = ultima_pulsacion + config.PAUSA_FIN_CODIGO
                if codigo and not pulsando and time.monotonic() >= fin_codigo:
                    fallos, bloqueada_hasta = evaluar_codigo(codigo, fallos, avisar, cola_registro, silenciar)
                    codigo = ""
                continue

            ahora = time.monotonic()

            if tipo.endswith("_EMPIEZA"):
                pulsando = True          # reloj parado hasta que se suelte
                continue
            if tipo.endswith("_REBOTE"):
                pulsando = False
                continue
            if tipo in ("MORSE", "ENVIAR"):
                pulsando = False

            if tipo == "PRESENCIA":
                if ahora >= activa_hasta:
                    print(f"Alguien a {valor:.0f} cm: cerradura despierta")
                    avisar("DESPIERTA")
                    cola_registro.put(("PRESENCIA", 0))
                activa_hasta = ahora + config.TIEMPO_ACTIVA
                continue

            # El orden importa: primero se mira si está bloqueada, luego si está dormida, y
            # solo si no es ninguna de las dos se hace caso al botón.
            if ahora < bloqueada_hasta:
                # Bloqueada: solo se puede silenciar la alarma, nunca abrir
                if tipo == "ENVIAR" and valor >= config.PULSACION_BORRAR:
                    print("Alarma silenciada (sigue bloqueada)")
                    silenciar.set()
                continue

            if ahora >= activa_hasta:
                print("Dormida: acércate al sensor")
                continue
            activa_hasta = max(activa_hasta, ahora + config.TIEMPO_ACTIVA)   # mientras pulses, no se duerme

            if tipo == "MORSE":
                codigo += "-" if valor >= config.PULSACION_LARGA else "."
                ultima_pulsacion = ahora
                print(f"   {codigo}")
                avisar("PULSO")
            elif tipo == "ENVIAR":
                if valor >= config.PULSACION_BORRAR:
                    if codigo:
                        print("   (borrado)")
                        codigo = ""
                        avisar("BORRAR")
                elif codigo:
                    fallos, bloqueada_hasta = evaluar_codigo(codigo, fallos, avisar, cola_registro, silenciar)
                    codigo = ""
    except KeyboardInterrupt:
        print("\nSaliendo...")
    finally:
        # --- 4) Cierre limpio: también se ejecuta con Ctrl+C ---
        terminar.set()
        if servidor_web is not None:
            servidor_web.terminate()     # el servidor no tiene nada que guardar: basta con pararlo
        # LEDs, zumbador y registro están parados en get() y no ven el Event: los despertamos con None
        cola_leds.put(None)
        cola_zumbador.put(None)
        cola_registro.put(None)
        for hilo in hilos:
            if hilo.is_alive():          # si el arranque falló, puede haber hilos sin empezar
                hilo.join()
        for dispositivo in (boton_morse, boton_enviar, led_ok, led_error, zumbador, sensor, alimentacion):
            if dispositivo is not None:
                dispositivo.close()
        if servidor_web is not None:
            servidor_web.join()


if __name__ == "__main__":
    main()
