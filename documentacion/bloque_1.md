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

### Programación

Como entorno de pruebas se usa el Programador de tareas de Windows. En un servidor Linux sería el `crontab` equivalente.

| Tarea | Fuentes | Frecuencia | Cron equivalente | Justificación |
|---|---|---|---|---|
| `P4_estado` | estado | Cada 5 min | `*/5 * * * *` | El origen se actualiza cada 3 min. 5 min evita pérdida de información sin sobrecargar el servicio. |
| `P4_horaria` | espiras, tramos, aire, meteo | Cada hora | `0 * * * *` | Espiras y aire se actualizan cada hora, así que capturar más a menudo duplicaría datos. <!-- COMPLETAR: justificar tramos y meteo --> |
| `P4_aemet` | aemet | Diaria 06:00 | `0 6 * * *` | La predicción se publica una vez al día. Una sola llamada evita errores 429. |

Opciones usadas: *ejecutar lo antes posible si se omitió un inicio* y *permitir en batería*. Suspensión del equipo desactivada durante la recogida.

### Evidencias

- Captura del Programador de tareas: `docs/evidencias/programador_tareas.png`
- Registro de ejecuciones: `data/raw/_registro/ejecuciones.csv`
- Recogida acumulada: <!-- COMPLETAR: nº de parquets de estado tras 24 h y rango de fechas -->

