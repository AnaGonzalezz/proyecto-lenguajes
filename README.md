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
- un visor web en JavaScript reproduce esa traza.

## Requisitos

- Python 3.11 o superior
- Un navegador moderno (Edge o Chrome)
- Java, solo si se quiere regenerar el parser desde la gramática (`antlr4-tools` lo descarga si no está instalado)

## Instalación

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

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
- Se puede ocultar para dar más espacio al visor.

**Otros**
- Tema claro y oscuro.
- Atajos de teclado; la tecla `?` muestra la ayuda.
- Descargar la traza en JSON o cargar una traza guardada.

## Subconjunto de Python soportado

**Tipos**
- Enteros, cadenas, booleanos, `None` y listas, que pueden ser anidadas.

**Sentencias**
- Asignación simple y múltiple (`a, b = b, a`).
- Asignación a índices (`lista[i] = x`).
- Asignación aumentada: `+=`, `-=`, `*=`, `//=`, `%=`, `**=`.
- `if` / `elif` / `else`, `while`, `for ... in`, `break`, `continue`, `pass`.
- `def` con parámetros y `return`. La recursión está soportada.

**Operadores**
- Aritméticos: `+`, `-`, `*`, `//`, `%`, `**`.
- Comparación: `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`.
- Lógicos: `and`, `or`, `not`.
- Indexación de listas y cadenas.

**Funciones y métodos integrados**
- Funciones: `print` (con `sep=` y `end=`), `len`, `range`, `str`, `int`.
- Métodos de listas: `append` y `pop`.

**Fuera del subconjunto**

Cualquier construcción fuera del subconjunto se rechaza con un mensaje en español que indica la línea. Entre ellas:

- clases, `import`, excepciones (`try`, `raise`), `lambda`, tuplas;
- el operador `/` y los números decimales;
- funciones anidadas, `global`, `with`, decoradores.

**Límites de seguridad**
- 10 000 pasos como máximo, para detectar ciclos infinitos.
- 200 llamadas anidadas como máximo.
- Exponentes de hasta 10 000.

## Análisis estático (Listener)

Antes de ejecutar, `trazador/analisis_estatico.py` recorre el árbol sintáctico con un Listener de ANTLR y hace cuatro cosas:

- **Rechaza** las construcciones que están fuera del subconjunto.
- **Mide** el código: líneas, funciones, ciclos, condicionales, anidamiento máximo y complejidad ciclomática por función.
- **Detecta recursión** directa (una función se llama a sí misma) e indirecta (a través de otras funciones).
- **Advierte** sobre estos problemas:
  - nombres usados sin definir, con sugerencia del nombre parecido;
  - variables que se asignan pero nunca se usan;
  - funciones que nunca se llaman;
  - código inalcanzable;
  - ciclos `while` que nunca terminan.

## Estructura del proyecto

```
gramatica/            Gramática Python3 de ANTLR (lexer y parser)
trazador/
  generado/           Lexer, parser, Visitor y Listener generados por ANTLR
  analizador.py       Construcción del árbol y errores de sintaxis en español
  analisis_estatico.py  Listener: subconjunto, métricas, recursión y advertencias
  interprete.py       Visitor: intérprete que ejecuta el programa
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

## Ejemplos

| Categoría | Programas |
|---|---|
| Fundamentos | Máximo común divisor (Euclides), suma de una lista, ciclos con `range` |
| Estructuras de datos | Pila (paréntesis balanceados), cola de turnos, matriz transpuesta, lista enlazada |
| Ordenamiento | Burbuja, selección, inserción, quicksort, merge sort |
| Búsqueda y recursión | Factorial, Fibonacci, búsqueda binaria, torres de Hanoi |
| Errores y análisis | Índice fuera de rango, advertencias del análisis estático |

Para regenerar las trazas y los visores autocontenidos de `ejemplos/salidas/`:

```powershell
python scripts\generar_ejemplos.py
```

## Pruebas

```powershell
python -m unittest discover -s pruebas -t .
```

Las pruebas cubren:

- el intérprete;
- el análisis estático;
- los métodos de listas;
- el detalle de la traza;
- el servidor: rutas, API y protecciones de origen.

Además, cada programa de ejemplo se compara con la salida de CPython para comprobar que el intérprete produce el mismo resultado.
