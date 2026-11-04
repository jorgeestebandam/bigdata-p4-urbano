## Práctica P4 — Ingesta de datos abiertos urbanos

### Fuentes de datos

| Fuente | Origen | Capa / endpoint | Clave | Frecuencia en origen | Frecuencia de captura | Histórico |
|---|---|---|---|---|---|---|
| Espiras de tráfico | Geoportal Valencia (ArcGIS) | `Trafico/MapServer/208` | No | Cada hora | Cada hora | No (se construye acumulando) |
| Tramos de tráfico | Geoportal Valencia (ArcGIS) | `Trafico/MapServer/188` | No | Tiempo real | Cada hora | No |
| Estado del tráfico | Geoportal Valencia (ArcGIS) | `Trafico/MapServer/192` | No | Cada 3 min | Cada 5 min | No |
| Calidad del aire | Geoportal Valencia (ArcGIS) | `MedioAmbiente/MapServer/156` | No | Horaria | Cada hora | Solo 2016–2022 (CKAN) |
| Meteo municipal | Geoportal Valencia (ArcGIS) | `MedioAmbiente/MapServer/157` | No | <!-- COMPLETAR --> | Cada hora | No |
| Predicción AEMET | AEMET OpenData | `prediccion/especifica/municipio/diaria/46250` | Sí (`API_KEY_AEMET`) | Diaria | Diaria, 06:00 | No |
| Histórico aire 2016–2022 | Portal CKAN `opendata.vlci.valencia.es` | `datastore_search` | No | Carga única | Una vez | Sí |

Licencia y fichas de los conjuntos: <!-- COMPLETAR con las URLs de las fichas del portal -->

### Diagrama de la ingesta

```mermaid
flowchart LR
    subgraph Fuentes
        G1["Geoportal ArcGIS<br/>espiras, tramos, estado,<br/>aire, meteo"]
        A1["AEMET OpenData<br/>predicción diaria 46250"]
        C1["Portal CKAN<br/>histórico aire 2016-2022"]
    end

    subgraph Programacion["Programador de tareas de Windows"]
        T1["P4_estado<br/>cada 5 min"]
        T2["P4_horaria<br/>cada hora"]
        T3["P4_aemet<br/>diaria 06:00"]
    end

    R["recolector.py<br/>reintentos + registro"]
    H["historico_aire.py<br/>carga única, --forzar"]

    subgraph Raw["data/raw"]
        P1["Parquet por fuente<br/>fecha=AAAA-MM-DD"]
        P2["calidad_aire/historico<br/>origen=2016_2021 y 2021_2022"]
        L["_registro/ejecuciones.csv"]
    end

    T1 --> R
    T2 --> R
    T3 --> R
    G1 --> R
    A1 -->|"2 pasos: URL y datos"| R
    R --> P1
    R --> L
    C1 --> H --> P2
```

### Implementación

- **Recolector** (`scripts/recolector/recolector.py`): un único punto de entrada, `python recolector.py espiras estado aemet ...`.
  - Reintentos con espera creciente ante errores de red, 429 y 5xx.
  - Cada captura se guarda en Parquet (snappy) en `data/raw/<ruta>/fecha=AAAA-MM-DD/<fuente>_<timestamp>.parquet`, con la columna `captura_utc`.
  - Cada ejecución añade una línea a `data/raw/_registro/ejecuciones.csv` (`captura_utc, fuente, ok, filas, error`).
  - Los fallos son independientes: si una fuente falla se registra y las demás continúan.
- **AEMET**: petición en dos pasos (la primera devuelve la URL de datos, la segunda la predicción). La clave está en `.env`, excluido de Git.
- **Coordenadas**: en las capas de puntos (espiras, aire) se añaden `longitud` y `latitud`. En tramos y estado (líneas) quedan nulas.
- **Histórico de aire** (`ingesta/historico_aire.py`): paginación con `datastore_search`, todos los valores como texto sin alterar y solo los nombres de columna normalizados. No repite la descarga si los datos existen, salvo con `--forzar`.

### Funcionamiento del recolector Python

El recolector (`scripts/recolector/recolector.py`) permite descargar datos de varias fuentes utilizando un único script. Recibe los nombres de las fuentes como argumentos y procesa cada una de forma independiente.

- **Selección de fuentes:** permite indicar qué datos recoger, por ejemplo, `python recolector.py espiras estado aemet`.
- **Descarga de datos:** para las capas del Geoportal de Valencia realiza peticiones a la API de ArcGIS. Si hay muchos registros, utiliza paginación para descargar todos los resultados.
- **Gestión de errores:** realiza hasta tres intentos ante errores de conexión, tiempo de espera, respuestas HTTP 429 o errores del servidor 5xx. Entre los intentos espera 10 y 20 segundos, respectivamente. Si una fuente falla, registra el error y continúa con las siguientes.
- **Tratamiento de los datos:** extrae los atributos de cada registro y añade las coordenadas `longitud` y `latitud` cuando están disponibles. En el caso de AEMET, realiza dos peticiones: una para obtener la URL de los datos y otra para descargar la predicción.
- **Guardado:** convierte los resultados a formato Parquet con compresión Snappy. Cada captura se guarda en una carpeta organizada por fuente y fecha, con un nombre que incluye la fecha y hora de la ejecución en UTC. También añade la columna `captura_utc` para identificar cuándo se recogieron los datos.
- **Registro de ejecuciones:** guarda en `data/raw/_registro/ejecuciones.csv` la fecha de captura, la fuente, el resultado de la ejecución, el número de filas y el error, si lo hay.
- **Configuración:** carga las variables de entorno desde el archivo `.env`. La clave de AEMET se obtiene mediante `API_KEY_AEMET`, por lo que no es necesario incluirla directamente en el código.

De esta forma, el recolector permite automatizar las capturas, mantener un histórico de los datos obtenidos y consultar los errores de cada ejecución.

### Funcionamiento del histórico de calidad del aire

El script `ingesta/historico_aire.py` se encarga de descargar los datos históricos de calidad del aire del portal CKAN de Valencia. A diferencia del recolector principal, está pensado para realizar una carga puntual de los datos de 2016–2022.

- **Descarga por páginas:** consulta la API `datastore_search` y descarga los registros en bloques de hasta 10.000 filas, utilizando el parámetro `offset` para continuar hasta que no quedan más resultados.
- **Normalización de columnas:** convierte los nombres de las columnas a minúsculas, elimina las tildes y sustituye los espacios y caracteres especiales por guiones bajos. Por ejemplo, `PM2.5` pasa a llamarse `pm2_5`.
- **Conservación de los valores:** guarda los datos como texto, sin modificar sus valores originales. Los valores nulos se mantienen como nulos.
- **Formato de salida:** escribe los registros en un archivo Parquet con compresión Snappy, dentro de `data/raw/calidad_aire/historico/`, organizados en carpetas según el origen.
- **Control de duplicados:** si ya existen archivos Parquet para un origen, omite la descarga por defecto. Si se utiliza el argumento `--forzar`, elimina la carpeta correspondiente y vuelve a descargar los datos.

Para ejecutar la carga histórica se utiliza `python historico_aire.py`. Si se necesita repetir la descarga, se puede ejecutar `python historico_aire.py --forzar`.

Esta separación permite mantener la captura periódica de datos actuales en el recolector principal y gestionar de forma independiente la carga inicial del histórico.
### Programación

Como entorno de pruebas se usa el Programador de tareas de Windows. En un servidor Linux sería el `crontab` equivalente.

| Tarea | Fuentes | Frecuencia | Cron equivalente | Justificación |
|---|---|---|---|---|
| `P4_estado` | estado | Cada 5 min | `*/5 * * * *` | El origen se actualiza cada 3 min. 5 min evita pérdida de información sin sobrecargar el servicio. |
| `P4_horaria` | espiras, tramos, aire, meteo | Cada hora | `0 * * * *` | Espiras y aire se actualizan cada hora, así que capturar más a menudo duplicaría datos. <!-- COMPLETAR: justificar tramos y meteo --> |
| `P4_aemet` | aemet | Diaria 06:00 | `0 6 * * *` | La predicción se publica una vez al día. Una sola llamada evita errores 429. |

Opciones usadas: *ejecutar lo antes posible si se omitió un inicio* y *permitir en batería*. Suspensión del equipo desactivada durante la recogida.

### Comparativa: recolector Python vs. Apache NiFi

| Aspecto | Recolector Python | Flujo NiFi |
|---|---|---|
| Tiempo de desarrollo | Requiere escribir código y controlar las peticiones, los errores y el guardado de datos. | Es más rápido para crear flujos sencillos, ya que se conectan y configuran procesadores visualmente. |
| Facilidad para depurar un fallo | Hay que revisar los logs y el código para encontrar el origen del error. | Permite observar los procesadores y consultar los errores de cada etapa desde la interfaz. |
| Visibilidad del estado en ejecución | Se puede consultar mediante logs y registros de las ejecuciones, pero hay que implementarlos. | Muestra visualmente los procesadores, los FlowFiles procesados y las colas entre etapas. |
| Facilidad de versionado en Git | Es sencillo versionar los scripts Python y revisar los cambios línea por línea. | Se puede exportar la definición del flujo a JSON, aunque los cambios en ese archivo pueden ser menos cómodos de revisar. |
| Recursos necesarios en el servidor | Necesita Python y las librerías utilizadas por el recolector, por lo que resulta ligero. | Necesita ejecutar el servicio NiFi, que requiere más recursos al mantener una aplicación de gestión de flujos en funcionamiento. |

### Conclusión

Para esta práctica, Python es la opción principal porque permite controlar mejor la lógica de ingesta, gestionar los errores de cada fuente y guardar los datos en Parquet de forma sencilla. NiFi destaca por su interfaz visual, que facilita el seguimiento de las ejecuciones y la detección de errores. Por tanto, Python resulta más adecuado para el recolector de este proyecto, mientras que NiFi es una buena alternativa para visualizar y gestionar flujos de datos.



