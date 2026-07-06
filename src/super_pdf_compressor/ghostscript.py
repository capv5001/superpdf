from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Callable


PROFILES = {"screen", "ebook", "printer", "prepress", "default"}


@dataclass(frozen=True)
class CompressionOptions:
    profile: str = "ebook"
    color_dpi: int | None = None
    gray_dpi: int | None = None
    mono_dpi: int | None = None
    grayscale: bool = False
    strip_metadata: bool = False
    linearize: bool = False


@dataclass(frozen=True)
class CompressionResult:
    input_path: Path
    output_path: Path
    original_bytes: int
    compressed_bytes: int
    command: list[str]
    linearized: bool = False

    @property
    def saved_bytes(self) -> int:
        return self.original_bytes - self.compressed_bytes

    @property
    def saved_percent(self) -> float:
        if self.original_bytes == 0:
            return 0.0
        return (self.saved_bytes / self.original_bytes) * 100


class CompressionError(RuntimeError):
    """Raised when PDF compression fails."""


def find_ghostscript() -> str | None:
    for candidate in ("gs", "gswin64c", "gswin32c"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def find_qpdf() -> str | None:
    return shutil.which("qpdf")


def build_command(
    gs_binary: str,
    input_path: Path,
    output_path: Path,
    options: CompressionOptions,
) -> list[str]:
    if options.profile not in PROFILES:
        raise ValueError(f"Unknown profile: {options.profile}")

    command = [
        gs_binary,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        f"-dPDFSETTINGS=/{options.profile}",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        "-dSAFER",
        "-dDetectDuplicateImages=true",
        "-dCompressFonts=true",
        "-dSubsetFonts=true",
        "-dAutoRotatePages=/None",
    ]

    if options.color_dpi:
        command.extend(
            [
                "-dColorImageDownsampleType=/Bicubic",
                "-dColorImageDownsampleThreshold=1.0",
                f"-dColorImageResolution={options.color_dpi}",
            ]
        )
    if options.gray_dpi:
        command.extend(
            [
                "-dGrayImageDownsampleType=/Bicubic",
                "-dGrayImageDownsampleThreshold=1.0",
                f"-dGrayImageResolution={options.gray_dpi}",
            ]
        )
    if options.mono_dpi:
        command.extend(
            [
                "-dMonoImageDownsampleType=/Subsample",
                "-dMonoImageDownsampleThreshold=1.0",
                f"-dMonoImageResolution={options.mono_dpi}",
            ]
        )
    if options.grayscale:
        command.extend(
            [
                "-sColorConversionStrategy=Gray",
                "-dProcessColorModel=/DeviceGray",
                "-dOverrideICC",
            ]
        )
    if options.strip_metadata:
        command.extend(["-dPreserveAnnots=false", "-dPreserveMarkedContent=false"])

    command.extend([f"-sOutputFile={output_path}", str(input_path)])
    return command


def compress_pdf(
    input_path: Path,
    output_path: Path,
    options: CompressionOptions,
    *,
    gs_binary: str | None = None,
    overwrite: bool = False,
    only_if_smaller: bool = False,
    dry_run: bool = False,
    progress_callback: Callable[[], None] | None = None,
) -> CompressionResult:
    input_path = input_path.resolve()
    output_path = output_path.resolve()

    if not input_path.exists():
        raise FileNotFoundError(input_path)
    if input_path.suffix.lower() != ".pdf":
        raise CompressionError(f"Input is not a PDF: {input_path}")
    if output_path.exists() and not overwrite:
        raise CompressionError(f"Output already exists: {output_path}")

    gs_binary = gs_binary or find_ghostscript()
    if dry_run and not gs_binary:
        gs_binary = "gs"
    if not gs_binary:
        raise CompressionError(
            "Ghostscript was not found. Install it and make sure 'gs' or 'gswin64c' is in PATH."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    original_bytes = input_path.stat().st_size
    command = build_command(gs_binary, input_path, output_path, options)

    if dry_run:
        return CompressionResult(input_path, output_path, original_bytes, 0, command)

    with tempfile.TemporaryDirectory(prefix="superpdf-") as tmp_dir:
        temp_output = Path(tmp_dir) / output_path.name
        command = build_command(gs_binary, input_path, temp_output, options)
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        while process.poll() is None:
            if progress_callback:
                progress_callback()
            time.sleep(0.12)
        stdout, stderr = process.communicate()
        if process.returncode != 0:
            stderr = stderr.strip() or stdout.strip()
            raise CompressionError(f"Ghostscript failed for {input_path}: {stderr}")

        final_temp = temp_output
        linearized = False
        if options.linearize:
            qpdf = find_qpdf()
            if qpdf:
                linearized_output = Path(tmp_dir) / f"linearized-{output_path.name}"
                qpdf_process = subprocess.run(
                    [qpdf, "--linearize", str(temp_output), str(linearized_output)],
                    capture_output=True,
                    text=True,
                )
                if qpdf_process.returncode == 0:
                    final_temp = linearized_output
                    linearized = True

        compressed_bytes = final_temp.stat().st_size
        if only_if_smaller and compressed_bytes >= original_bytes:
            raise CompressionError(
                f"Compressed file is not smaller ({compressed_bytes} >= {original_bytes} bytes)."
            )

        shutil.move(str(final_temp), str(output_path))

    return CompressionResult(
        input_path=input_path,
        output_path=output_path,
        original_bytes=original_bytes,
        compressed_bytes=output_path.stat().st_size,
        command=command,
        linearized=linearized,
    )
