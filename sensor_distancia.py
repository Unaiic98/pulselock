# Sensor Grove Ultrasonic Distance Sensor v2.0.
# Usa UN SOLO cable de señal para mandar el pulso y recibir el eco, así que el pin
# tiene que cambiar de salida a entrada en cada medida. gpiozero no sabe hacer eso
# (su DistanceSensor necesita dos pines), por eso usamos lgpio, la librería que
# gpiozero usa por debajo en la Pi 5 y que ya viene instalada.

import statistics
import time

import lgpio

VELOCIDAD_SONIDO = 34300   # cm/s
ESPERA_MAXIMA = 0.03       # s; más que esto = no ha vuelto eco (nada delante o fuera de rango)


# Funciona como un murciélago: manda un sonido y cronometra cuánto tarda en volver.
#   distancia = tiempo * velocidad del sonido / 2     (entre 2 porque va y vuelve)
# Es la única clase del proyecto: agrupa el pin y el chip abiertos, que hay que cerrar al final.
class SensorDistancia:
    def __init__(self, pin):
        self.pin = pin
        self.chip = self._abrir_chip()

    @staticmethod
    def _abrir_chip():
        # En la Pi 5 los pines del conector están en el chip RP1, que según la versión
        # del sistema es gpiochip0 o gpiochip4. Lo reconocemos porque tiene 54 líneas.
        for numero in (0, 4):
            try:
                chip = lgpio.gpiochip_open(numero)
            except lgpio.error:
                continue
            if lgpio.gpio_get_chip_info(chip)[1] >= 54:
                return chip
            lgpio.gpiochip_close(chip)
        raise RuntimeError("No encuentro el chip GPIO de la Raspberry Pi")

    def _liberar(self):
        # gpio_free da error si el pin no estaba reservado (la primera vez); no pasa nada
        try:
            lgpio.gpio_free(self.chip, self.pin)
        except lgpio.error:
            pass

    def _medir_una_vez(self):
        chip, pin = self.chip, self.pin

        # 1) Pulso de disparo de 10 microsegundos
        self._liberar()
        lgpio.gpio_claim_output(chip, pin, 0)
        time.sleep(0.000002)
        lgpio.gpio_write(chip, pin, 1)
        time.sleep(0.00001)
        lgpio.gpio_write(chip, pin, 0)

        # 2) El mismo pin pasa a entrada para escuchar el eco
        self._liberar()
        lgpio.gpio_claim_input(chip, pin)

        # Primer bucle: esperar a que EMPIECE el eco. Segundo: medir cuánto DURA.
        # Los dos tienen límite de tiempo; sin él, si no vuelve eco el hilo se colgaría aquí.
        limite = time.perf_counter() + ESPERA_MAXIMA
        while lgpio.gpio_read(chip, pin) == 0:
            if time.perf_counter() > limite:
                return None
        inicio = time.perf_counter()
        while lgpio.gpio_read(chip, pin) == 1:
            if time.perf_counter() - inicio > ESPERA_MAXIMA:
                return None

        # 3) El eco dura lo que tarda el sonido en ir y volver: dividimos entre 2
        return (time.perf_counter() - inicio) * VELOCIDAD_SONIDO / 2

    def medir(self, repeticiones=3):
        # La mediana de 3 medidas descarta una medida rara. Pasa sobre todo si otro hilo
        # se queda el GIL justo mientras cronometramos el eco.
        medidas = []
        for _ in range(repeticiones):
            d = self._medir_una_vez()
            if d is not None:
                medidas.append(d)
            time.sleep(0.01)
        return statistics.median(medidas) if medidas else None

    def close(self):
        self._liberar()
        lgpio.gpiochip_close(self.chip)


if __name__ == "__main__":
    import config

    sensor = SensorDistancia(config.PIN_DISTANCIA)
    try:
        while True:
            d = sensor.medir()
            print("sin eco" if d is None else f"{d:6.1f} cm")
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        sensor.close()
