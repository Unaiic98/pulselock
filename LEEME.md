# PulseLock: cerradura Morse con Raspberry Pi 5

Arquitectura de Computadores · Grupo 4

## Ficheros
| Fichero | Qué hace |
|---|---|
| `config.py` | Pines, tiempos y ajustes. Lo único que hay que tocar si cambia un cable. |
| `clave.py` | Guarda y comprueba la clave (hash PBKDF2 con sal). |
| `cerradura.py` | El programa: 6 hilos que se comunican por colas. También lanza la web en otro proceso. |
| `sensor_distancia.py` | Lee el sensor de ultrasonidos Grove (un solo cable de señal). |
| `servidor.py` + `web/index.html` | Página web (FastAPI) con los intentos y el botón «Auditar contraseña». Va en su propio proceso. |
| `auditoria.py` | Fuerza bruta con 1, 2 y 4 procesos y medida del speedup. |
| `prueba_sin_hardware.py` | Prueba todo con pines simulados. |
| `prueba_hardware.py` | Prueba cada pieza conectada, una a una. |

## Cómo se usa la cerradura
- **Acércate** a menos de 50 cm del sensor: pitido corto y parpadeo de los dos LEDs. Se queda despierta mientras estés delante y 30 s más.
- **Botón 1:** pulsación corta = `.`, larga (más de 0,4 s) = `-`.
- **Botón 2:** pulsación corta = enviar el código ya. Mantenido 1 s = borrar lo metido.
- Si no tocas el botón 2, el código se envía solo tras 2 s sin pulsar.
- **Correcto:** dos pitidos y LED del botón 1 encendido 2 s.
- **Fallo:** pitido largo y LED del botón 2 encendido 1 s.
- **3 fallos:** bloqueo de 30 s, LEDs alternándose y alarma 10 s. Mantener el botón 2 silencia la alarma, pero no desbloquea.
- La clave inicial es `..-.` (corta, corta, larga, corta).

## Cableado (con la Pi APAGADA)
| Módulo | Señal | Pin de la Pi |
|---|---|---|
| **Botón 1 (Morse)** | GND | pin 6 |
| | VCC | pin 1 (3,3 V) |
| | botón | pin 11 (GPIO17) |
| | LED | pin 13 (GPIO27) |
| **Botón 2 (Enviar)** | GND | pin 9 |
| | VCC | pin 31 (GPIO6, el programa lo pone a 3,3 V) |
| | LED | pin 15 (GPIO22) |
| | botón | pin 16 (GPIO23) |
| **Ultrasonidos** | GND (negro) | pin 14 |
| | VCC (rojo) | pin 17 (3,3 V) |
| | SIG (amarillo) | pin 29 (GPIO5) |
| | blanco | sin conectar |
| **Zumbador** | GND (negro) | pin 20 |
| | VCC (rojo) | pin 4 (5 V) |
| | SIG (amarillo) | pin 18 (GPIO24) |
| | blanco | sin conectar |

**El zumbador es el ÚNICO módulo que puede ir a 5 V**, porque su señal solo va de la Pi al módulo. Los botones y el ultrasonidos devuelven señal a la Pi, y a 5 V podrían dañarla.

## Instalar FastAPI (una vez)
```bash
sudo apt install python3-fastapi python3-uvicorn
```
Si apt no los encuentra: `pip install fastapi uvicorn --break-system-packages`.

## Orden para probar
```bash
cd ~/proyecto/cerradura
python3 prueba_sin_hardware.py   # sin nada conectado; tiene que acabar en TODO BIEN
python3 prueba_hardware.py       # con todo conectado, pieza a pieza
python3 cerradura.py             # la cerradura y la web en http://grupo4.local:8000
python3 auditoria.py
```

Si falta una pieza, pon su pin a `None` en `config.py` (`PIN_DISTANCIA` o `PIN_ZUMBADOR`) y el resto sigue funcionando.

## Hilos y procesos
| Hilo / proceso | Por qué así |
|---|---|
| `boton_morse`, `boton_enviar` | La misma función en 2 hilos. Esperan al usuario (E/S): un hilo apenas gasta CPU. |
| `presencia` | Mide la distancia cada 0,1 s. Mientras espera, suelta el GIL. |
| `leds` | Ejecuta las órdenes de luz sin frenar al programa principal. |
| `zumbador` | Separado de los LEDs: la alarma dura 10 s y no debe retrasar las luces. |
| `registro` | Escribir en la SD es lento: así no se nota al pulsar. |
| Proceso `servidor_web` | Aislado de la cerradura: si la web falla o va lenta, la cerradura sigue. FastAPI atiende cada petición en un hilo, y un `Lock` protege el estado de la auditoría. |
| Proceso `auditoria` + Pool de 1, 2 y 4 | Cálculo puro: cada proceso tiene su propio GIL y puede ocupar un núcleo. Va con `os.nice(10)` para que la cerradura tenga prioridad. |

Sincronización: `Queue` entre hilos (ya está protegida por dentro), `multiprocessing.Queue` entre procesos, `Event terminar` para el cierre limpio, `Event silenciar` para cortar la alarma y `Lock` en el fichero de la clave y en el estado de la auditoría.
