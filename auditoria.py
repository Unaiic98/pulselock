# Auditoría: intenta adivinar la clave por fuerza bruta repartiendo el trabajo entre
# 1, 2 y 4 procesos, y mide cuánto se acelera.
#   python3 auditoria.py [longitud_max]

import itertools
import os
import sys
import time
from multiprocessing import Pool

import clave


# Lista de todas las claves posibles. product(".-", repeat=2) da: ..  .-  -.  --
# Con n símbolos hay 2^n claves, así que cada símbolo más duplica el trabajo.
# Hasta 7 símbolos: 2 + 4 + 8 + ... + 128 = 254.
def generar_codigos(longitud_max):
    codigos = []
    for n in range(1, longitud_max + 1):
        for combinacion in itertools.product(".-", repeat=n):
            codigos.append("".join(combinacion))
    return codigos


# Es como corregir 254 exámenes: un profesor solo tarda mucho; cuatro se reparten la pila.
# Son procesos y no hilos porque es cálculo puro: así cada uno tiene su propio GIL.
# No comparten nada entre ellos, por eso aquí no hace falta ningún Lock.
def atacar(codigos, procesos):
    inicio = time.perf_counter()
    # Pool reparte la lista entre 'procesos' procesos; cada uno puede usar un núcleo
    with Pool(processes=procesos) as pool:
        # map aplica comprobar_clave a cada código y devuelve los resultados EN ORDEN.
        # chunksize=4: se reparten de 4 en 4 para no gastar tiempo en mandar mensajes sueltos.
        aciertos = pool.map(clave.comprobar_clave, codigos, chunksize=4)
    duracion = time.perf_counter() - inicio

    encontradas = [c for c, ok in zip(codigos, aciertos) if ok]
    return encontradas, duracion


def auditar(longitud_max, procesos_a_probar=(1, 2, 4)):
    """Hace el ataque con 1, 2 y 4 procesos y devuelve una fila por cada uno, según acaba.
    Es un generador (yield) para que la web pueda enseñar cada fila sin esperar al final."""
    clave.preparar_clave()
    codigos = generar_codigos(longitud_max)
    tiempo_1 = None
    for procesos in procesos_a_probar:
        encontradas, duracion = atacar(codigos, procesos)
        if tiempo_1 is None:
            tiempo_1 = duracion
        # speedup = cuántas veces más rápido que con 1 proceso
        # eficiencia = qué parte de los procesos se aprovecha (1.0 = perfecto)
        # No llega a 4x con 4 procesos por la ley de Amdahl: crear los procesos, repartir y
        # juntar resultados lo hace uno solo y esa parte no se acelera.
        speedup = tiempo_1 / duracion
        yield {
            "procesos": procesos,
            "codigos": len(codigos),
            "tiempo": round(duracion, 2),
            "speedup": round(speedup, 2),
            "eficiencia": round(speedup / procesos, 2),
            "encontrada": encontradas[0] if encontradas else None,
        }


def main():
    longitud_max = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    print(f"Auditoría hasta {longitud_max} símbolos, {os.cpu_count()} núcleos\n")
    print(f"{'Procesos':>8} | {'Tiempo':>8} | {'Speedup':>7} | {'Eficiencia':>10}")
    print("-" * 44)
    for fila in auditar(longitud_max):
        print(f"{fila['procesos']:>8} | {fila['tiempo']:>7.2f}s | {fila['speedup']:>6.2f}x | {fila['eficiencia']:>9.0%}")

    print()
    if fila["encontrada"]:
        print(f"Clave encontrada: {fila['encontrada']} -> DÉBIL, se rompe en {fila['tiempo']:.1f} s")
    else:
        print(f"Clave no encontrada con hasta {longitud_max} símbolos -> resiste este ataque")

    # Ritmo con 4 procesos: cuánto tardaría un atacante con claves más largas
    por_segundo = fila["codigos"] / fila["tiempo"]
    print(f"\nRitmo con 4 procesos: {por_segundo:.0f} códigos/s")
    for n in (8, 12, 16):
        total = 2 ** (n + 1) - 2
        print(f"  Hasta {n:>2} símbolos: {total:>7} códigos -> {total / por_segundo:>8.0f} s")


if __name__ == "__main__":
    main()
