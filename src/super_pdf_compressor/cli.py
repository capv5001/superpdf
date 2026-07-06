from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
import time

from . import __version__
from .ghostscript import (
    CompressionError,
    CompressionOptions,
    PROFILES,
    compress_pdf,
    find_ghostscript,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="superpdf",
        description="Compress PDFs from the command line using Ghostscript.",
    )
    parser.add_argument("input", type=Path, help="PDF file or directory to compress.")
    parser.add_argument("-o", "--output", type=Path, help="Output PDF path for single-file mode.")
    parser.add_argument("--out-dir", type=Path, help="Output directory for batch mode.")
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        default="ebook",
        help="Ghostscript compression profile. Default: ebook.",
    )
    parser.add_argument("--color-dpi", type=int, help="Downsample color images to this DPI.")
    parser.add_argument("--gray-dpi", type=int, help="Downsample grayscale images to this DPI.")
    parser.add_argument("--mono-dpi", type=int, help="Downsample monochrome images to this DPI.")
    parser.add_argument("--grayscale", action="store_true", help="Convert output to grayscale.")
    parser.add_argument("--strip-metadata", action="store_true", help="Try to remove extra metadata.")
    parser.add_argument("--linearize", action="store_true", help="Linearize output if qpdf is installed.")
    parser.add_argument("--recursive", action="store_true", help="Find PDFs recursively in directory mode.")
    parser.add_argument("--suffix", default=".compressed", help="Suffix for generated files. Default: .compressed.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output files.")
    parser.add_argument("--in-place", action="store_true", help="Replace the input file with the compressed file.")
    parser.add_argument(
        "--only-if-smaller",
        action="store_true",
        help="Keep output only when compression reduces file size.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print commands without running them.")
    parser.add_argument("--no-progress", action="store_true", help="Disable the live progress indicator.")
    parser.add_argument("--quiet", action="store_true", help="Only print errors.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def iter_inputs(path: Path, recursive: bool) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise CompressionError(f"Input does not exist: {path}")
    pattern = "**/*.pdf" if recursive else "*.pdf"
    return sorted(p for p in path.glob(pattern) if p.is_file())


def output_for(input_path: Path, args: argparse.Namespace, multiple: bool) -> Path:
    if args.in_place:
        return input_path.with_suffix(f".superpdf-tmp{input_path.suffix}")
    if args.output:
        if multiple:
            raise CompressionError("--output can only be used with a single input file.")
        return args.output
    if args.out_dir:
        return args.out_dir / f"{input_path.stem}{args.suffix}{input_path.suffix}"
    return input_path.with_name(f"{input_path.stem}{args.suffix}{input_path.suffix}")


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def print_result(result, *, quiet: bool, dry_run: bool) -> None:
    if quiet:
        return
    if dry_run:
        print(" ".join(f'"{part}"' if " " in part else part for part in result.command))
        return

    saved = result.saved_percent
    print(
        f"{result.input_path.name} -> {result.output_path} "
        f"({format_bytes(result.original_bytes)} to {format_bytes(result.compressed_bytes)}, "
        f"{saved:.1f}% saved)"
    )


class ProgressPrinter:
    def __init__(self, *, enabled: bool, label: str) -> None:
        self.enabled = enabled
        self.label = label
        self.index = 0
        self.last_draw = 0.0
        self.width = max(10, min(28, shutil.get_terminal_size((80, 20)).columns // 4))

    def tick(self) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        if now - self.last_draw < 0.08:
            return
        self.last_draw = now
        self.index = (self.index + 1) % self.width
        bar = ["-"] * self.width
        bar[self.index] = "#"
        print(f"\r{self.label} [{' '.join(bar)}] compressing...", end="", flush=True)

    def done(self) -> None:
        if self.enabled:
            print("\r" + " " * shutil.get_terminal_size((80, 20)).columns + "\r", end="", flush=True)


def replace_in_place(original: Path, temp_output: Path, *, overwrite: bool) -> None:
    backup = original.with_suffix(f"{original.suffix}.bak")
    if backup.exists() and not overwrite:
        raise CompressionError(f"Backup already exists: {backup}")
    original.replace(backup)
    temp_output.replace(original)
    backup.unlink()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    options = CompressionOptions(
        profile=args.profile,
        color_dpi=args.color_dpi,
        gray_dpi=args.gray_dpi,
        mono_dpi=args.mono_dpi,
        grayscale=args.grayscale,
        strip_metadata=args.strip_metadata,
        linearize=args.linearize,
    )

    try:
        gs_binary = find_ghostscript()
        inputs = iter_inputs(args.input, args.recursive)
        if not inputs:
            raise CompressionError("No PDF files found.")

        multiple = len(inputs) > 1
        failures = 0
        show_progress = not args.quiet and not args.dry_run and not args.no_progress
        for position, input_path in enumerate(inputs, start=1):
            progress = ProgressPrinter(
                enabled=show_progress,
                label=f"[{position}/{len(inputs)}] {input_path.name}",
            )
            try:
                out_path = output_for(input_path, args, multiple)
                result = compress_pdf(
                    input_path,
                    out_path,
                    options,
                    gs_binary=gs_binary,
                    overwrite=args.overwrite or args.in_place,
                    only_if_smaller=args.only_if_smaller,
                    dry_run=args.dry_run,
                    progress_callback=progress.tick,
                )
                progress.done()
                if args.in_place and not args.dry_run:
                    replace_in_place(input_path, out_path, overwrite=args.overwrite)
                    result = result.__class__(
                        input_path=result.input_path,
                        output_path=input_path.resolve(),
                        original_bytes=result.original_bytes,
                        compressed_bytes=input_path.stat().st_size,
                        command=result.command,
                        linearized=result.linearized,
                    )
                print_result(result, quiet=args.quiet, dry_run=args.dry_run)
            except (CompressionError, FileNotFoundError, ValueError) as exc:
                progress.done()
                failures += 1
                print(f"error: {input_path}: {exc}", file=sys.stderr)
        return 1 if failures else 0
    except (CompressionError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
