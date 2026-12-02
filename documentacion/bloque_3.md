## Bloque 3 · Data Lake

### Estado

El Data Lake ya está desplegado. Se usa **MinIO** como almacenamiento de objetos compatible con S3, levantado con Docker Compose (`docker-compose.yml`):

- **API S3:** `http://localhost:9000`
- **Consola web:** `http://localhost:9001`
- **Usuario:** `admin`. La contraseña se lee de la variable `MINIO_PASSWORD` del archivo `.env`, excluido de Git.
- **Persistencia:** volumen Docker `minio-data`.

Se ha creado el bucket **`datalake`**, que será el destino de los datos de la ingesta.

La conexión se comprueba con `mini-io/verificar_conexion.py`, que lista los buckets disponibles a través de la API S3 (`boto3`).

### Captura de la consola de MinIO

Bucket `datalake` creado en la consola web de MinIO:

![Consola web de MinIO con el bucket datalake](../docs/minio-bucket-datalake.png)
