# Super PDF Compressor

Aplicacion web y CLI para comprimir archivos PDF con Ghostscript. El mismo repositorio se puede ejecutar localmente, instalar como comando o desplegar directamente en Railway.

## Funciones

- Carga de PDF mediante selector o drag and drop.
- Tres niveles de compresion.
- Progreso visual y descarga del resultado.
- Validacion de tipo, firma y tamano del archivo.
- El original se elimina inmediatamente despues de procesarlo.
- Descarga unica y eliminacion del resultado al terminar la respuesta.
- Limpieza periodica de trabajos abandonados.
- API documentada en `/docs`.
- CLI `superpdf` para automatizaciones.
- Imagen Docker con Ghostscript y qpdf incluidos.

## Desplegar en Railway

1. Sube este repositorio a GitHub.
2. En Railway, selecciona **New Project > Deploy from GitHub repo**.
3. Selecciona el repositorio.
4. Railway detectara `railway.json` y construira el `Dockerfile`.
5. En **Settings > Networking**, genera un dominio publico.

No necesitas configurar un comando de inicio ni instalar Ghostscript manualmente.

### Variables opcionales

| Variable | Default | Descripcion |
| --- | ---: | --- |
| `MAX_UPLOAD_MB` | `100` | Tamano maximo por PDF |
| `JOB_TTL_MINUTES` | `5` | Tiempo maximo para descargar un resultado |
| `PROCESSING_TTL_MINUTES` | `30` | Limite de seguridad para trabajos bloqueados |
| `MAX_WORKERS` | `2` | Compresiones simultaneas |
| `SUPERPDF_WORK_DIR` | temporal del sistema | Directorio base de trabajo |

Para una instancia pequena de Railway se recomienda mantener `MAX_WORKERS=1` o `2`.

## Ejecutar la web localmente

Requisitos:

- Python 3.9+
- Ghostscript disponible en `PATH`
- qpdf opcional

Windows:

```powershell
winget install ArtifexSoftware.Ghostscript
python -m pip install -e .
superpdf-web
```

Abre `http://localhost:8000`.

Tambien puedes usar Docker:

```bash
docker build -t superpdf .
docker run --rm -p 8000:8000 superpdf
```

## CLI

Comprimir un PDF:

```bash
superpdf input.pdf -o output.pdf
```

Compresion agresiva:

```bash
superpdf input.pdf -o output.pdf --profile screen
```

Procesar una carpeta:

```bash
superpdf ./pdfs --out-dir ./compressed --recursive
```

Perfiles disponibles:

| Perfil | Uso |
| --- | --- |
| `screen` | Maxima compresion |
| `ebook` | Balance para lectura digital |
| `printer` | Calidad alta para impresion |
| `prepress` | Calidad muy alta |
| `default` | Compresion conservadora |

## API

Crear trabajo:

```bash
curl -X POST http://localhost:8000/api/jobs \
  -F "file=@documento.pdf" \
  -F "profile=ebook" \
  -F "grayscale=false"
```

Consultar estado:

```bash
curl http://localhost:8000/api/jobs/JOB_ID
```

La documentacion interactiva queda disponible en `/docs`.

## Pruebas

PowerShell:

```powershell
$env:PYTHONPATH='src'; python -m unittest discover -s tests
```

## Arquitectura

```text
Browser -> FastAPI -> ThreadPool -> Ghostscript/qpdf
                 \-> archivos temporales con expiracion
```

La version actual usa memoria para el estado y el sistema temporal efimero del contenedor para procesar archivos. No utiliza base de datos, S3 ni historial. El original se borra al terminar la compresion y el resultado se borra al completar su primera descarga. Para escalar horizontalmente habria que conservar estas mismas garantias de eliminacion en la infraestructura compartida elegida.

## Licencia

MIT
