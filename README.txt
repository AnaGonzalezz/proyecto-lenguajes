VisualizadorPython
==================

Proyecto final de Lenguajes de Programación
Universidad Nacional de Colombia

Integrantes:
  - David Santiago Velasquez Gomez   <dvelasquezg@unal.edu.co>
  - Ana Maria Gonzalez Hernandez     <anagonzalezhe@unal.edu.co>
  - Jose Arturo Herrera Rivera       <joherrerar@unal.edu.co>


1. QUÉ ES
---------

Visualizador de ejecución paso a paso para un subconjunto de Python 3.

El usuario escribe un programa y la herramienta lo ejecuta. Luego permite
recorrer la ejecución hacia adelante y hacia atrás, y en cada paso muestra:
  - la línea que se ejecuta,
  - las variables y la pila de llamadas,
  - las listas y diccionarios en memoria,
  - la salida del programa.

El procesamiento del lenguaje se hace con ANTLR v4 (Python3 target):
  - Lexer y parser generados desde la gramática Python3 de grammars-v4.
  - Listener (trazador/analisis_estatico.py): análisis estático sin ejecutar.
    Rechaza construcciones fuera del subconjunto, calcula métricas, detecta
    recursión y emite advertencias.
  - Visitor (trazador/interprete.py): intérprete que ejecuta el árbol
    sintáctico y registra cada paso en una traza JSON.
  - Transformación (trazador/transformaciones.py): corrige y renombra el
    código fuente usando las posiciones de los tokens de ANTLR.
  - Visor web (visor/): reproduce la traza en el navegador.


2. REQUISITOS
-------------

  - Python 3.11 o superior (probado con Python 3.11.9 en Windows 11).
  - Un navegador moderno: Edge o Chrome.
  - Java 11 o superior, solo si se quiere regenerar el parser desde la
    gramática. El parser generado ya viene incluido en trazador/generado/.


3. INSTALACIÓN
--------------

Desde la carpeta del proyecto:

  Windows (PowerShell):
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

  Linux o macOS:
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

requirements.txt instala:
  - antlr4-python3-runtime 4.13.2: runtime del parser.
  - antlr4-tools: herramienta para generar el parser.


4. COMPILACIÓN (GENERAR EL PARSER CON ANTLR)
--------------------------------------------

No es necesario: el parser ya está generado en trazador/generado/.

Para regenerarlo desde gramatica/Python3Lexer.g4 y gramatica/Python3Parser.g4:

  Windows:
    .\scripts\generar_parser.ps1

El script ejecuta ANTLR 4.13.2 con -Dlanguage=Python3 -visitor -listener.


5. EJECUCIÓN
------------

5.1 Aplicación web con editor (recomendado)

    python -m trazador --servir

  Abre el navegador en http://127.0.0.1:8000/
    - "Abrir el editor" (/app): escribir código y ejecutarlo con Ctrl+Enter.
    - "Ejemplos": abre cualquiera de los 21 programas de ejemplo.

  Opciones:
    --puerto 8080      usa otro puerto (por defecto 8000)
    --sin-navegador    no abre el navegador automáticamente

  Para detener el servidor: Ctrl+C en la consola.

5.2 Línea de comandos

    python -m trazador ejemplos\02_factorial.py
        Imprime la traza JSON en la consola.

    python -m trazador ejemplos\02_factorial.py -o traza.json
        Guarda la traza en un archivo JSON.

    python -m trazador ejemplos\02_factorial.py --html factorial.html
        Genera un visor autocontenido. Es un solo archivo HTML que se abre
        con doble clic, sin servidor.

    python -m trazador ejemplos\09_advertencias.py --corregir
        Imprime el programa corregido. Los cambios hechos se listan en la
        salida de errores.

    python -m trazador ejemplos\21_inventario.py --renombrar total suma_total
        Renombra un símbolo respetando su ámbito.

    Opciones adicionales:
      --linea N                  con --renombrar: línea donde está la
                                 variable local que se quiere renombrar
      --salida-codigo ARCHIVO    guarda el código transformado en un archivo
      -h, --help                 muestra la ayuda

  Códigos de salida:
    0  sin errores
    1  el programa terminó con error, o la transformación no fue posible
    2  argumentos o archivo inválidos


6. USO DEL VISOR
----------------

  Controles:
    - Adelante y atrás, reproducir con cuatro velocidades, ir al inicio o al
      final.
    - Paso sobre: ejecuta una llamada completa.
    - Salir de función: avanza hasta que la función retorna.
    - Volver a la llamada: regresa al paso donde se llamó la función.
    - Continuar: avanza hasta el siguiente punto de interrupción. Los puntos
      se ponen con un clic en el margen del código.

  Línea de llamadas:
    Cada llamada a función es una barra, desde que se llama hasta que retorna.
    La recursión se ve como una escalera. Un carril aparte marca cada print.

  Pestañas:
    Variables          variables globales y marcos de la pila
    Referencias        listas y diccionarios como objetos, variables como
                       flechas
    Algoritmo          listas como barras y enteros como índices
    Árbol de llamadas  la recursión completa como árbol
    Análisis           métricas, advertencias, perfil y árbol sintáctico

  Editor:
    - Análisis en vivo: errores y advertencias en el margen mientras se
      escribe.
    - Corregir: cambia nombres mal escritos por su sugerencia y elimina el
      código inalcanzable. Muestra los cambios y permite deshacerlos.
    - Renombrar: renombra el nombre bajo el cursor. Una variable local solo
      cambia dentro de su función.
    - Compartir: copia un enlace con el código.

  La tecla ? muestra los atajos de teclado y un glosario.


7. SUBCONJUNTO DE PYTHON SOPORTADO
----------------------------------

  Tipos:
    int, float, str, bool, None, listas, tuplas y diccionarios (anidables).

  Sentencias:
    - Asignación simple, múltiple y con desempaquetado.
    - Asignación a índices y claves.
    - Asignación aumentada: += -= *= /= //= %= **=
    - if / elif / else, while, for ... in, break, continue, pass.
    - def y return (incluso varios valores). Recursión directa e indirecta.

  Expresiones:
    - Aritméticas: + - * / // % **
    - Comparación: == != < <= > >= in, not in, is, is not
    - Lógicas: and, or, not, y la expresión condicional x if c else y
    - Índices y rebanadas de lectura: texto[1:4], lista[::-1]
    - Comprensiones de listas y generadores como argumento.
    - f-strings con formato: f"{total:.2f}", f"{x=}"

  Funciones integradas:
    print, len, range, str, int, float, bool, abs, round, max, min, sum,
    sorted, reversed, enumerate, zip, list, tuple

  Métodos:
    Listas:        append pop insert remove index count sort reverse extend
    Cadenas:       upper lower title strip split join replace find count
                   startswith endswith isdigit
    Diccionarios:  get keys values items pop

  Fuera del subconjunto:
    Se rechazan antes de ejecutar, con un mensaje en español y la línea:
      - clases, import, try/raise, lambda, conjuntos;
      - funciones anidadas, global, with, decoradores;
      - asignación a rebanadas;
      - funciones integradas no listadas (input, open, ...).

  Límites:
    10 000 pasos, 200 llamadas anidadas y exponentes de hasta 10 000.


8. EJEMPLOS
-----------

  Carpeta ejemplos/ (21 programas). En ejemplos/salidas/ están sus trazas
  JSON y sus visores HTML autocontenidos.

    01-07  Fundamentos y recursión: Euclides, factorial, Fibonacci,
           burbuja, búsqueda binaria, suma de lista, range.
    08     Error de ejecución: índice fuera de rango.
    09     Advertencias del análisis estático.
    10-13  Ordenamiento: selección, inserción, quicksort, merge sort.
    14-17  Estructuras de datos: pila, cola, matriz, lista enlazada.
    18     Torres de Hanoi.
    19     ENTRADA INVÁLIDA: error de sintaxis (paréntesis sin cerrar).
    20     ENTRADA INVÁLIDA: construcción no soportada (import).
    21     Diccionarios, tuplas, decimales y f-strings: inventario.

  Ejemplos de manipulación (entrada y salida) en
  ejemplos/salidas/transformaciones/:
    09_advertencias_corregido.py   Corregir: nombre mal escrito y código
                                   inalcanzable
    13_merge_sort_renombrado.py    Renombrar la variable local 'izquierda'
                                   de ordenar(); el parámetro del mismo
                                   nombre en mezclar() no cambia
    21_inventario_renombrado.py    Renombrar la variable global 'total'
    cambios.txt                    Comando usado y cambios de cada caso,
                                   más dos casos rechazados (nombre ya en
                                   uso y programa con error de sintaxis)

  Para regenerar ejemplos/salidas/ (trazas, visores y transformaciones):
    python scripts\generar_ejemplos.py


9. PRUEBAS
----------

    python -m unittest discover -s pruebas -t .

  108 pruebas. Cubren:
    - el intérprete y el análisis estático;
    - los mensajes de error;
    - la corrección y el renombrado;
    - el servidor y su API.
  Cada programa de ejemplo y los programas del subconjunto ampliado se
  comparan con la salida real de CPython.


10. ESTRUCTURA
--------------

  gramatica/                Gramática Python3 de ANTLR (grammars-v4)
  trazador/generado/        Lexer, parser, Visitor y Listener generados
  trazador/analizador.py    Árbol sintáctico y errores de sintaxis en
                            español
  trazador/analisis_estatico.py   Listener: subconjunto, métricas,
                                  advertencias
  trazador/interprete.py    Visitor: intérprete
  trazador/subconjunto.py   Funciones y métodos integrados soportados
  trazador/transformaciones.py    Corrección y renombrado de código
  trazador/traza.py         Registro de pasos y serialización JSON
  trazador/entorno.py       Marcos de pila y funciones de usuario
  trazador/exportar_html.py Visor autocontenido
  trazador/servidor.py      Servidor local y API
  trazador/__main__.py      Línea de comandos
  visor/                    Página de inicio, editor y visor
  ejemplos/                 Programas de ejemplo
  pruebas/                  Pruebas unitarias
  scripts/                  Generación del parser y de los ejemplos
