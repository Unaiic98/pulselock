# PulseLock

Cerradura para Raspberry Pi 5 que se abre con una clave en código Morse. Combina hilos para el hardware y procesos para el cálculo en paralelo.

**Arquitectura de Computadores · Grupo 4 · Universidad de Deusto**
Unai De Isusi, Gorka Labilla y Eneko Axpe

## Qué hace

- Se despierta cuando alguien se acerca a menos de 50 cm.
- Lee la clave en Morse con un botón y la envía con otro.
- Avisa con dos LEDs y un zumbador.
- Se bloquea 30 segundos tras 3 fallos, y reiniciar no quita el bloqueo.
- Guarda los intentos y los muestra en una página web.
- Audita la clave por fuerza bruta con 1, 2 y 4 procesos y mide la mejora.

## Cómo funciona

```mermaid
flowchart LR
    B[2 hilos de botones] --> P[Programa principal]
    S[Hilo de presencia] --> P
    P --> L[Hilo de LEDs]
    P --> Z[Hilo del zumbador]
    P --> R[Hilo de registro]
    R --> D[(SQLite)]
    D --> W[Proceso web]
    W --> A[Proceso de auditoría]
    A --> N[Pool de 1, 2 y 4 procesos]
```

- **Hilos para el hardware:** casi todo el tiempo están esperando, así que apenas gastan CPU. Se comunican mediante colas.
- **Procesos para la auditoría:** es cálculo puro. Cada proceso tiene su propio GIL y puede ocupar un núcleo.
- **Web en otro proceso:** si falla o va lenta, la cerradura sigue funcionando.

## Resultados

Tiempos de la auditoría medidos en la Raspberry Pi 5:

| Procesos | Tiempo | Speedup | Eficiencia |
|---:|---:|---:|---:|
| 1 | 7,43 s | 1,00 | 100 % |
| 2 | 3,80 s | 1,96 | 98 % |
| 4 | 2,08 s | 3,57 | 89 % |

## Cómo ejecutarlo

En la Raspberry Pi:

```bash
sudo apt install python3-fastapi python3-uvicorn
git clone https://github.com/Unaiic98/pulselock.git
cd pulselock
python3 prueba_hardware.py
python3 cerradura.py
```

La web se abre en `http://grupo4.local:8000`. La clave inicial de la demo es `..-.`.

Para probarlo con pines simulados, sin conectar nada: `python3 prueba_sin_hardware.py`.

## Seguridad

- La clave se guarda como hash PBKDF2 con sal, no en texto plano.
- La clave de fábrica está en `config.py` solo para la demo. En un uso real habría que cambiarla.

## Más información

El cableado, el uso de los botones y la explicación de cada fichero están en [LEEME.md](LEEME.md).
