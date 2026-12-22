# Configuración de la cerradura.
# Si cambiamos un cable de pin o queremos otros tiempos, solo tocamos este fichero.

# Pines (numeración BCM). Cada módulo Grove LED Button tiene dos señales: botón y LED.
# Comprobado en la Pi con diagnostico_boton.py: en el botón 2 los dupont van cruzados.
PIN_BOTON_MORSE = 17      # botón 1 (amarillo, pin 11): pulsación corta = ".", larga = "-"
PIN_LED_OK = 27           # LED del botón 1 (blanco, pin 13): parpadea con cada pulsación y al abrir
PIN_BOTON_ENVIAR = 23     # botón 2 (pin 16): corto = enviar ya, largo = borrar / silenciar
PIN_LED_ERROR = 22        # LED del botón 2 (pin 15): se enciende al fallar
PIN_ZUMBADOR = 24         # zumbador (pin 18); None = sin sonido
PIN_DISTANCIA = 5         # sensor de ultrasonidos (pin 29); None = sin sensor, la cerradura no se duerme

# La Pi solo tiene dos pines de 3,3 V (1 y 17) y hay tres módulos que los necesitan.
# Este GPIO se pone a 1 al arrancar y alimenta el módulo del botón 2 (consume muy poco).
PIN_ALIMENTACION_EXTRA = 6

# Los Grove LED Button dan nivel BAJO al pulsar (comprobado en la Pi).
BOTONES_ACTIVOS_EN_BAJO = True

# Tiempos (en segundos)
PULSACION_LARGA = 0.4     # si dura más que esto es "-", si no es "."
PULSACION_MINIMA = 0.03   # más corta que esto es un rebote y se ignora
PULSACION_BORRAR = 1.0    # botón 2 mantenido este tiempo: borra (o silencia la alarma si está bloqueada)
PAUSA_FIN_CODIGO = 2      # sin pulsar este tiempo (con el botón suelto), el código se envía solo
TIEMPO_BLOQUEO = 30       # cuánto dura el bloqueo tras 3 fallos
TIEMPO_ALARMA = 10        # cuánto suena el zumbador al bloquearse
TIEMPO_ACTIVA = 30        # tras ver a alguien (o una pulsación), cuánto sigue escuchando

# Sensor de presencia
DISTANCIA_PRESENCIA = 50  # cm: más cerca que esto es que hay alguien
PERIODO_SENSOR = 0.1      # cada cuánto se mide (el sensor necesita al menos 60 ms entre medidas)
LECTURAS_CONFIRMAR = 2    # medidas seguidas "cerca" para creérselo (filtra ecos falsos)
REPETIR_PRESENCIA = 5     # si alguien se queda delante, se vuelve a avisar cada tanto para no dormirse

# Seguridad
MAX_FALLOS = 3
CLAVE_INICIAL = "..-."    # corta, corta, larga, corta
ITERACIONES = 100_000     # veces que se repite el hash (ver clave.py)

# Página web (http://grupo4.local:8000 desde el portátil)
ARRANCAR_WEB = True       # cerradura.py lanza el servidor web en un proceso aparte
PUERTO_WEB = 8000
AUDITORIA_LONGITUD = 7    # el botón "Auditar" prueba todas las claves de hasta 7 símbolos (254)

# Ficheros donde se guardan los datos
FICHERO_CLAVE = "clave.json"
FICHERO_BD = "registro.db"
FICHERO_ESTADO = "estado.json"   # fallos y bloqueo, para que reiniciar no los borre
