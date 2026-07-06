from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
import os
import re
import shutil
import tempfile
import threading
import time
from typing import AsyncIterator
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles

from .ghostscript import CompressionOptions, PROFILES, compress_pdf, find_ghostscript


APP_DIR = Path(__file__).parent
STATIC_DIR = APP_DIR / "static"
WORK_DIR = Path(os.getenv("SUPERPDF_WORK_DIR", tempfile.gettempdir())) / "superpdf-web"
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "100")) * 1024 * 1024
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_MINUTES", "5")) * 60
PROCESSING_TTL_SECONDS = int(os.getenv("PROCESSING_TTL_MINUTES", "30")) * 60
MAX_WORKERS = max(1, int(os.getenv("MAX_WORKERS", "2")))
CLEANUP_INTERVAL_SECONDS = 30


@dataclass
class Job:
    id: str
    filename: str
    input_path: Path
    output_path: Path
    profile: str
    original_bytes: int
    status: str = "queued"
    phase: str = "Esperando turno"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    compressed_bytes: int | None = None
    saved_percent: float | None = None
    error: str | None = None

    def public(self) -> dict[str, object]:
        data = asdict(self)
        data.pop("input_path")
        data.pop("output_path")
        data["download_url"] = f"/api/jobs/{self.id}/download" if self.status == "done" else None
        return data


jobs: dict[str, Job] = {}
jobs_lock = threading.Lock()
executor = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="superpdf")
cleanup_stop = threading.Event()


def cleanup_loop() -> None:
    while not cleanup_stop.wait(CLEANUP_INTERVAL_SECONDS):
        cleanup_expired_jobs()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    cleanup_stop.clear()
    cleaner = threading.Thread(target=cleanup_loop, name="superpdf-cleanup", daemon=True)
    cleaner.start()
    cleanup_expired_jobs()
    yield
    cleanup_stop.set()
    cleaner.join(timeout=2)


app = FastAPI(
    title="Super PDF Compressor",
    description="Compress PDFs with Ghostscript.",
    version="0.2.0",
    lifespan=lifespan,
)


def safe_filename(filename: str | None) -> str:
    source = Path(filename or "document.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", source).strip(" .")
    if not cleaned.lower().endswith(".pdf"):
        cleaned += ".pdf"
    return cleaned or "document.pdf"


def cleanup_expired_jobs() -> None:
    now = time.time()
    expired: list[Job] = []
    with jobs_lock:
        for job_id, job in list(jobs.items()):
            ttl = PROCESSING_TTL_SECONDS if job.status in {"queued", "processing"} else JOB_TTL_SECONDS
            if job.updated_at < now - ttl:
                expired.append(jobs.pop(job_id))
    for job in expired:
        shutil.rmtree(job.input_path.parent, ignore_errors=True)


def update_job(job_id: str, **changes: object) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        for key, value in changes.items():
            setattr(job, key, value)
        job.updated_at = time.time()


def process_job(job_id: str, options: CompressionOptions) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return
    try:
        update_job(job_id, status="processing", phase="Optimizando imagenes y fuentes")
        result = compress_pdf(
            job.input_path,
            job.output_path,
            options,
            gs_binary=find_ghostscript(),
            overwrite=True,
        )
        if result.compressed_bytes >= result.original_bytes:
            shutil.copy2(job.input_path, job.output_path)
            compressed_bytes = result.original_bytes
            saved_percent = 0.0
            phase = "El archivo ya estaba optimizado"
        else:
            compressed_bytes = result.compressed_bytes
            saved_percent = round(result.saved_percent, 1)
            phase = "Archivo listo"
        update_job(
            job_id,
            status="done",
            phase=phase,
            compressed_bytes=compressed_bytes,
            saved_percent=saved_percent,
        )
    except Exception as exc:
        update_job(job_id, status="error", phase="No se pudo comprimir", error=str(exc))
    finally:
        job.input_path.unlink(missing_ok=True)


def delete_job(job_id: str) -> None:
    with jobs_lock:
        job = jobs.pop(job_id, None)
    if job:
        shutil.rmtree(job.output_path.parent, ignore_errors=True)


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "ghostscript": bool(find_ghostscript())}


@app.post("/api/jobs", status_code=202)
async def create_job(
    file: UploadFile = File(...),
    profile: str = Form("ebook"),
    grayscale: bool = Form(False),
) -> dict[str, object]:
    cleanup_expired_jobs()
    if profile not in PROFILES:
        raise HTTPException(status_code=400, detail="Perfil de compresion invalido.")

    filename = safe_filename(file.filename)
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="Solo se permiten archivos PDF.")

    job_id = uuid4().hex
    job_dir = WORK_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    input_path = job_dir / "input.pdf"
    output_path = job_dir / f"{Path(filename).stem}-comprimido.pdf"

    size = 0
    header = b""
    try:
        with input_path.open("wb") as destination:
            while chunk := await file.read(1024 * 1024):
                if not header:
                    header = chunk[:5]
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"El archivo supera el limite de {MAX_UPLOAD_BYTES // 1024 // 1024} MB.",
                    )
                destination.write(chunk)
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        await file.close()

    if header != b"%PDF-":
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=415, detail="El archivo no parece ser un PDF valido.")

    job = Job(
        id=job_id,
        filename=filename,
        input_path=input_path,
        output_path=output_path,
        profile=profile,
        original_bytes=size,
    )
    with jobs_lock:
        jobs[job_id] = job

    options = CompressionOptions(profile=profile, grayscale=grayscale, linearize=True)
    executor.submit(process_job, job_id, options)
    return job.public()


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, object]:
    cleanup_expired_jobs()
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Trabajo no encontrado o expirado.")
        return job.public()


@app.get("/api/jobs/{job_id}/download")
def download_job(job_id: str) -> FileResponse:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job.status != "done" or not job.output_path.exists():
            raise HTTPException(status_code=404, detail="El archivo aun no esta disponible.")
        job.status = "downloading"
        job.phase = "Descarga unica iniciada"
        job.updated_at = time.time()
        path = job.output_path
        filename = path.name
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=filename,
        background=BackgroundTask(delete_job, job_id),
    )


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


def run() -> None:
    import uvicorn

    uvicorn.run(
        "super_pdf_compressor.web:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
    )
