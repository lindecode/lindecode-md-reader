#!/usr/bin/env python3
# Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT
"""Empaquetador en Python para generar el ejecutable standalone de LindeCode MD Reader (.exe)."""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import venv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
ENTRY_SCRIPT = PROJECT_ROOT / "server.py"
WEB_DIR = PROJECT_ROOT / "web"
LOGO_PNG = WEB_DIR / "assets" / "md-reader.png"
BUILD_REQUIREMENTS = PROJECT_ROOT / "requirements-build.txt"
DEFAULT_APP_NAME = "lindecode-md-reader"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_to_ico(png_path: Path, ico_path: Path) -> Path:
    """Envuelve un PNG válido en un archivo ICO estándar (PNG-in-ICO) sin dependencias externas."""
    png_bytes = png_path.read_bytes()
    if len(png_bytes) < 24 or not png_bytes.startswith(PNG_SIGNATURE) or png_bytes[12:16] != b"IHDR":
        raise ValueError(f"El archivo no es un PNG válido: {png_path}")

    width, height = struct.unpack(">II", png_bytes[16:24])
    ico_width = 0 if width >= 256 else width
    ico_height = 0 if height >= 256 else height

    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", ico_width, ico_height, 0, 0, 1, 32, len(png_bytes), 22)

    ico_path.parent.mkdir(parents=True, exist_ok=True)
    ico_path.write_bytes(header + entry + png_bytes)
    return ico_path


def venv_python_path(venv_dir: Path) -> Path:
    """Devuelve la ruta al intérprete Python dentro del entorno virtual según el sistema operativo."""
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def has_pyinstaller(python_exe: Path) -> bool:
    """Verifica si PyInstaller está disponible en el intérprete indicado."""
    result = subprocess.run(
        [str(python_exe), "-m", "PyInstaller", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def prepare_build_python(base_python: Path, venv_dir: Path, use_system_python: bool, install_deps: bool) -> Path:
    """Prepara el intérprete Python de compilación e instala PyInstaller si hace falta."""
    if use_system_python:
        target_python = base_python
    else:
        target_python = venv_python_path(venv_dir)
        if not target_python.exists():
            print(f"[1/3] Creando entorno virtual de compilación en {venv_dir}...")
            if base_python.resolve() == Path(sys.executable).resolve():
                venv.EnvBuilder(with_pip=True).create(venv_dir)
            else:
                subprocess.run([str(base_python), "-m", "venv", str(venv_dir)], check=True)

    if not has_pyinstaller(target_python):
        if not install_deps:
            raise RuntimeError(
                "PyInstaller no está instalado en el intérprete seleccionado. "
                "Ejecuta sin --no-install o instala con: pip install -r requirements-build.txt"
            )
        print("[2/3] Instalando dependencias de empaquetado (PyInstaller)...")
        cmd = [str(target_python), "-m", "pip", "install", "--upgrade", "pip"]
        subprocess.run(cmd, check=True)
        install_cmd = [str(target_python), "-m", "pip", "install", "-r", str(BUILD_REQUIREMENTS)]
        subprocess.run(install_cmd, check=True)
    else:
        print("[2/3] PyInstaller ya está disponible en el entorno de compilación.")

    return target_python


def build_executable(
    python_exe: Path,
    app_name: str = DEFAULT_APP_NAME,
    onefile: bool = True,
    clean: bool = True,
    dist_dir: Path | None = None,
    work_dir: Path | None = None,
) -> Path:
    """Ejecuta PyInstaller para generar el ejecutable standalone con los activos web embebidos."""
    resolved_dist = (dist_dir or (PROJECT_ROOT / "dist")).resolve()
    resolved_work = (work_dir or (PROJECT_ROOT / "build")).resolve()
    spec_dir = resolved_work

    if clean:
        for path in (resolved_work, resolved_dist):
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)

    add_data_arg = f"{WEB_DIR}{os.pathsep}web"
    cmd = [
        str(python_exe),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile" if onefile else "--onedir",
        "--name",
        app_name,
        "--distpath",
        str(resolved_dist),
        "--workpath",
        str(resolved_work / "pyinstaller"),
        "--specpath",
        str(spec_dir),
        "--add-data",
        add_data_arg,
        "--hidden-import",
        "tkinter",
        "--hidden-import",
        "tkinter.filedialog",
    ]

    if LOGO_PNG.is_file():
        ico_file = png_to_ico(LOGO_PNG, resolved_work / f"{app_name}.ico")
        cmd.extend(["--icon", str(ico_file)])

    cmd.append(str(ENTRY_SCRIPT))

    print(f"[3/3] Compilando ejecutable ({'onefile' if onefile else 'onedir'})...")
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)

    exe_suffix = ".exe" if os.name == "nt" else ""
    if onefile:
        return resolved_dist / f"{app_name}{exe_suffix}"
    return resolved_dist / app_name / f"{app_name}{exe_suffix}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Genera el ejecutable standalone (.exe en Windows) de LindeCode MD Reader con PyInstaller."
    )
    parser.add_argument(
        "--python",
        type=Path,
        default=Path(sys.executable),
        help="Ruta al intérprete Python base para compilar (por defecto: el intérprete actual).",
    )
    parser.add_argument(
        "--venv-dir",
        type=Path,
        default=PROJECT_ROOT / ".venv-build",
        help="Carpeta del entorno virtual aislado de compilación (default: .venv-build).",
    )
    parser.add_argument(
        "--system-python",
        action="store_true",
        help="Usa directamente el intérprete indicado sin crear entorno virtual.",
    )
    parser.add_argument(
        "--no-install",
        action="store_true",
        help="No instala PyInstaller automáticamente si falta.",
    )
    parser.add_argument(
        "--onedir",
        action="store_true",
        help="Genera carpeta distribuible (--onedir) en lugar de un único ejecutable (--onefile).",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Conserva los directorios temporales build/ y dist/ anteriores.",
    )
    parser.add_argument(
        "--name",
        default=DEFAULT_APP_NAME,
        help=f"Nombre base del ejecutable (default: {DEFAULT_APP_NAME}).",
    )
    args = parser.parse_args()

    try:
        build_python = prepare_build_python(
            base_python=args.python,
            venv_dir=args.venv_dir,
            use_system_python=args.system_python,
            install_deps=not args.no_install,
        )
        artifact = build_executable(
            python_exe=build_python,
            app_name=args.name,
            onefile=not args.onedir,
            clean=not args.no_clean,
        )
    except (subprocess.CalledProcessError, RuntimeError, ValueError) as exc:
        print(f"\nError durante la generación del ejecutable: {exc}", file=sys.stderr)
        print(
            "Sugerencia: si usas una versión preliminar de Python aún no soportada por PyInstaller, "
            "especifica una versión estable instalada con --python (por ejemplo Python 3.13).",
            file=sys.stderr,
        )
        return 1

    print(f"\nEjecutable generado correctamente: {artifact}")
    print(f"Ejemplo de uso: \"{artifact}\" --roots \"{PROJECT_ROOT.parent}\" --port 8766")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
