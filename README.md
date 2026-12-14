# VisualizadorPython

Visualizador de ejecución paso a paso para un subconjunto de Python 3. Proyecto final de **Lenguajes de Programación**, Universidad Nacional de Colombia.

Integrantes:

- David Santiago Velasquez Gomez <dvelasquezg@unal.edu.co>
- Ana Maria Gonzalez Hernandez <anagonzalezhe@unal.edu.co>
- Jose Arturo Herrera Rivera <joherrerar@unal.edu.co>


Escribes un programa y el visualizador lo ejecuta. Después puedes recorrer la ejecución hacia adelante y hacia atrás y ver en cada paso:

- la línea que corre,
- las variables,
- la pila de llamadas,
- las listas en memoria,
- lo que imprime el programa.

Todo el procesamiento del lenguaje se hace con **ANTLR v4**:

- un **Listener** analiza el programa sin ejecutarlo;
- un **Visitor** lo interpreta y registra cada paso en una traza JSON;
- un módulo de **transformación** usa los tokens de ANTLR para corregir y renombrar código fuente;
- un visor web en JavaScript reproduce esa traza.

## Requisitos

- Python 3.11 o superior (probado con Python 3.11.9 en Windows 11)
- Un navegador moderno (Edge o Chrome)
- Java, solo si se quiere regenerar el parser desde la gramática (`antlr4-tools` lo descarga si no está instalado)

## Instalación

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

En Linux o macOS la activación es `source .venv/bin/activate`.

`requirements.txt` instala dos paquetes: `antlr4-python3-runtime` 4.13.2, que es el runtime del parser, y `antlr4-tools`, que trae la herramienta para generar el parser.

El parser generado ya viene incluido en `trazador/generado/`. Para volver a generarlo desde la gramática:

```powershell
.\scripts\generar_parser.ps1
```

## Uso

### Aplicación web con editor (recomendado)

```powershell
python -m trazador --servir
```

Este comando inicia un servidor local y abre el navegador en la página de inicio, `http://127.0.0.1:8000/`. Desde ahí:

- **Abrir el editor** lleva a `/app`, donde se escribe el código y se ejecuta con `Ctrl + Enter`.
- La sección **Ejemplos** abre cualquiera de los programas de ejemplo directamente en el editor.

Opciones del servidor:

| Opción | Efecto |
|---|---|
| `--puerto 8080` | Usa otro puerto (el predeterminado es 8000) |
| `--sin-navegador` | No abre el navegador automáticamente |

El servidor solo escucha en `127.0.0.1` y rechaza peticiones que vengan de otros orígenes.

### Línea de comandos

```powershell
python -m trazador ejemplos\02_factorial.py
python -m trazador ejemplos\02_factorial.py -o traza.json
python -m trazador ejemplos\02_factorial.py --html factorial.html
```

| Comando | Qué hace |
|---|---|
| Solo el programa | Imprime la traza JSON en la consola |
| `-o` | Guarda la traza en JSON |
| `--html` | Genera un visor autocontenido: un solo archivo HTML con la traza embebida, que se abre sin servidor |
| `--corregir` | Imprime el programa corregido: nombres mal escritos cambiados por su sugerencia y código inalcanzable eliminado |
| `--renombrar VIEJO NUEVO` | Renombra una variable o función respetando su ámbito |
| `--linea N` | Con `--renombrar`: línea donde está la variable local que se quiere renombrar |
| `--salida-codigo ARCHIVO` | Guarda el código transformado en un archivo en lugar de imprimirlo |

```powershell
python -m trazador ejemplos\09_advertencias.py --corregir --salida-codigo corregido.py
python -m trazador ejemplos\21_inventario.py --renombrar total suma_total
```

## El visor

**Controles de reproducción**
- Avanzar, retroceder, reproducir con cuatro velocidades.
- Ir al inicio o al final.
- *Paso sobre*: ejecuta una llamada completa.
- *Salir de función*: avanza hasta que la función retorna.
- *Volver a la llamada*: regresa al paso donde se llamó la función actual.
- *Continuar*: avanza hasta el siguiente punto de interrupción. Los puntos se ponen con un clic en el margen del código.

**Código ejecutado**
- Marca la línea actual y la anterior.
- Tiene un mapa de calor con las veces que se ha ejecutado cada línea.

**Línea de llamadas**
- Cada llamada a función es una barra con sus argumentos, por ejemplo `factorial(3)`. La barra empieza al llamar la función y termina al retornar, y muestra el valor devuelto.
- Las llamadas hechas desde otra función bajan un nivel, así que la recursión se ve como una escalera.
- Las llamadas abiertas en el paso actual aparecen resaltadas: son la pila en ese momento.
- Un carril aparte muestra lo que imprime cada `print`.
- Un clic en una barra lleva a esa llamada.

**Pestañas**

| Pestaña | Contenido |
|---|---|
| Variables | Variables globales y marcos de la pila, con los cambios resaltados |
| Referencias | Las listas como objetos en memoria y las variables como flechas: muestra cuándo dos variables comparten la misma lista |
| Algoritmo | Las listas como barras y los enteros como índices sobre ellas, útil para ordenamientos y búsquedas |
| Árbol de llamadas | La recursión completa como árbol, con los valores de retorno |
| Análisis | Métricas del código, funciones, advertencias del análisis estático y el árbol sintáctico de ANTLR |

**Editor**
- Resaltado de sintaxis.
- Análisis en vivo mientras se escribe: marca errores de sintaxis, construcciones no soportadas y advertencias en el margen.
- Botón *Compartir*: genera un enlace con el código.
- Botón *Corregir*: aplica las correcciones automáticas y muestra la lista de cambios con un botón *Deshacer*.
- Botón *Renombrar*: renombra el nombre que está bajo el cursor; una variable local solo cambia dentro de su función.
- Se puede ocultar para dar más espacio al visor.

**Otros**
- Tema claro y oscuro.
- Atajos de teclado; la tecla `?` muestra la ayuda.
- Descargar la traza en JSON o cargar una traza guardada.

## Subconjunto de Python soportado

**Tipos**
- Enteros, decimales (`float`), cadenas, booleanos y `None`.
- Listas, tuplas y diccionarios, que pueden anidarse.

**Sentencias**
- Asignación simple, múltiple y con desempaquetado (`a, b = b, a`, `x, y = punto`).
- Asignación a índices y claves (`lista[i] = x`, `edades["ana"] = 20`).
- Asignación aumentada: `+=`, `-=`, `*=`, `/=`, `//=`, `%=`, `**=`.
- `if` / `elif` / `else`, `while`, `for ... in`, `break`, `continue`, `pass`.
- `def` con parámetros y `return`, que puede devolver varios valores. La recursión está soportada.

**Expresiones**
- Aritméticas: `+`, `-`, `*`, `/`, `//`, `%`, `**`.
- Comparación: `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `is`, `is not`.
- Lógicas: `and`, `or`, `not`, y la expresión condicional `x if c else y`.
- Índices y rebanadas de lectura (`texto[1:4]`, `lista[::-1]`).
- Comprensiones de listas con varios `for` e `if`, y generadores como argumento (`sum(x * x for x in datos)`).
- f-strings con formato (`f"{total:.2f}"`, `f"{nombre!r:>8}"`, `f"{x=}"`).

**Funciones y métodos integrados**
- Funciones: `print` (con `sep=` y `end=`), `len`, `range`, `str`, `int`, `float`, `bool`, `abs`, `round`, `max`, `min`, `sum`, `sorted` (con `reverse=`), `reversed`, `enumerate`, `zip`, `list`, `tuple`.
- Listas: `append`, `pop`, `insert`, `remove`, `index`, `count`, `sort` (con `reverse=`), `reverse`, `extend`.
- Cadenas: `upper`, `lower`, `title`, `strip`, `split`, `join`, `replace`, `find`, `count`, `startswith`, `endswith`, `isdigit`.
- Diccionarios: `get`, `keys`, `values`, `items`, `pop`.

**Fuera del subconjunto**

Cualquier construcción fuera del subconjunto se rechaza con un mensaje en español que indica la línea, antes de ejecutar. Entre ellas:

- clases, `import`, excepciones (`try`, `raise`), `lambda`, conjuntos y comprensiones de diccionarios;
- asignación a rebanadas, argumentos por nombre en funciones propias, valores por defecto;
- funciones anidadas, `global`, `with`, decoradores;
- funciones integradas no listadas arriba, como `input` u `open`.

**Límites de seguridad**
- 10 000 pasos como máximo, para detectar ciclos infinitos.
- 200 llamadas anidadas como máximo.
- Exponentes de hasta 10 000.

## Análisis estático (Listener)

Antes de ejecutar, `trazador/analisis_estatico.py` recorre el árbol sintáctico con un Listener de ANTLR y hace cuatro cosas:

- **Rechaza** las construcciones que están fuera del subconjunto.
- **Mide** el código: líneas, funciones, ciclos, condicionales, anidamiento máximo y complejidad ciclomática por función.
- **Detecta recursión** directa (una función se llama a sí misma) e indirecta (a través de otras funciones).
- **Rechaza** las funciones integradas de Python que no están en el subconjunto (por ejemplo `input`), salvo que el programa defina una función con ese nombre.
- **Advierte** sobre estos problemas:
  - nombres usados sin definir, con sugerencia del nombre parecido (también dentro de f-strings);
  - variables que se asignan pero nunca se usan;
  - funciones que nunca se llaman;
  - código inalcanzable;
  - ciclos `while` que nunca terminan.

Los errores de sintaxis se explican a partir de los tokens de ANTLR: por ejemplo "falta un valor después de '+'", "este '(' no se cerró con ')'" o "para comparar se usa '=='".

## Transformación de código fuente

`trazador/transformaciones.py` modifica el programa original sin perder su formato. Primero obtiene del parser de ANTLR la posición exacta, en caracteres, de cada token. Luego reemplaza solo esos fragmentos y conserva comentarios, espacios y líneas en blanco. El resultado se vuelve a analizar para garantizar que sigue siendo válido.

- **Corregir**:
  - cambia cada nombre sin definir por la sugerencia del análisis estático, por ejemplo `totl` por `total`;
  - elimina el código inalcanzable que hay después de `return`, `break` o `continue`.
- **Renombrar** respeta los ámbitos:
  - una variable local o un parámetro solo cambia dentro de su función;
  - un nombre global cambia en todo el programa, menos en las funciones que tienen una variable local con ese nombre;
  - no toca los atributos (`.append`) ni los nombres de argumentos (`sep=`), y sí cambia los nombres dentro de f-strings;
  - rechaza los nombres inválidos, las palabras reservadas, las funciones integradas y los nombres que ya están en uso.

## Estructura del proyecto

```
gramatica/            Gramática Python3 de ANTLR (lexer y parser)
trazador/
  generado/           Lexer, parser, Visitor y Listener generados por ANTLR
  analizador.py       Construcción del árbol y errores de sintaxis en español
  analisis_estatico.py  Listener: subconjunto, métricas, recursión y advertencias
  interprete.py       Visitor: intérprete que ejecuta el programa
  subconjunto.py      Funciones y métodos integrados que forman parte del subconjunto
  transformaciones.py Corrección automática y renombrado de símbolos
  entorno.py          Marcos de la pila y funciones de usuario
  traza.py            Registro de pasos y serialización a JSON
  exportar_html.py    Visor autocontenido con la traza embebida
  servidor.py         Servidor local: páginas y API
  __main__.py         Línea de comandos
visor/
  inicio.html         Página de inicio
  visor.html          Editor y visor
  fuentes/            Tipografías
ejemplos/             Programas de ejemplo (salidas/ tiene sus trazas y visores)
pruebas/              Pruebas unitarias
scripts/              Generación del parser y de los ejemplos
```

### API del servidor

| Ruta | Descripción |
|---|---|
| `GET /` | Página de inicio |
| `GET /app` | Editor y visor |
| `GET /api/ejemplos` | Lista de ejemplos con categoría, título, descripción y código |
| `POST /api/trazar` | Recibe `{"codigo", "nombre"}` y devuelve la traza completa |
| `POST /api/analizar` | Recibe `{"codigo"}` y devuelve el error de sintaxis, los problemas y las advertencias, sin ejecutar |
| `POST /api/transformar` | Recibe `{"codigo", "accion": "corregir"}` o `{"codigo", "accion": "renombrar", "nombre", "nuevo", "linea"}` y devuelve `{"codigo", "cambios"}` |

### Formato de la traza

La traza es un objeto JSON con estas claves:

| Clave | Contenido |
|---|---|
| `source` | El código fuente |
| `steps` | La lista de pasos |
| `profile` | Veces que se ejecutó cada línea y profundidad máxima de la pila |
| `analysis` | Métricas, funciones, problemas y advertencias |
| `parseTree` | El árbol sintáctico |

Cada paso tiene estos campos:

- `event`: `line`, `call`, `return`, `print` o `error`;
- `line`: la línea que se ejecuta;
- `globals`: las variables globales;
- `stack`: la pila, con un marco por llamada que incluye sus variables locales y su valor de retorno;
- `output`: la salida acumulada;
- `detail`: una explicación en español del paso.

Los valores se guardan con su tipo, por ejemplo `{"type": "int", "value": 3}`. Las listas y los diccionarios llevan además un `id`, que permite ver cuándo dos variables comparten el mismo objeto.

## Ejemplos

| Categoría | Programas |
|---|---|
| Fundamentos | Máximo común divisor (Euclides), suma de una lista, ciclos con `range` |
| Estructuras de datos | Pila (paréntesis balanceados), cola de turnos, matriz transpuesta, lista enlazada, inventario con diccionarios |
| Ordenamiento | Burbuja, selección, inserción, quicksort, merge sort |
| Búsqueda y recursión | Factorial, Fibonacci, búsqueda binaria, torres de Hanoi |
| Errores y análisis | Índice fuera de rango, advertencias del análisis estático, error de sintaxis (paréntesis sin cerrar), construcción no soportada (`import`) |

Los ejemplos de manipulación están en `ejemplos/salidas/transformaciones/`. Cada archivo es la salida de aplicar una transformación a un ejemplo:

| Archivo de salida | Transformación |
|---|---|
| `09_advertencias_corregido.py` | *Corregir*: cambia `totl` por `total` y elimina el código inalcanzable |
| `13_merge_sort_renombrado.py` | *Renombrar* la variable local `izquierda` de `ordenar()`; el parámetro con el mismo nombre en `mezclar()` no cambia |
| `21_inventario_renombrado.py` | *Renombrar* la variable global `total` |
| `cambios.txt` | Comando y cambios de cada caso, más dos casos rechazados |

Para regenerar las trazas, los visores autocontenidos y las transformaciones de `ejemplos/salidas/`:

```powershell
python scripts\generar_ejemplos.py
```

## Pruebas

```powershell
python -m unittest discover -s pruebas -t .
```

Las pruebas cubren:

- el intérprete y el subconjunto ampliado, comparado con la salida real de CPython;
- los mensajes de error de sintaxis y de ejecución;
- el análisis estático;
- la corrección y el renombrado de código;
- los métodos de listas;
- el detalle de la traza;
- el servidor: rutas, API y protecciones de origen.

## Créditos

La gramática de `gramatica/` es la gramática Python3 del repositorio [grammars-v4](https://github.com/antlr/grammars-v4) de ANTLR.

Además, cada programa de ejemplo se compara con la salida de CPython para comprobar que el intérprete produce el mismo resultado.
