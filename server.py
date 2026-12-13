#!/usr/bin/env python3
# Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT
"""LindeCode MD Reader — Servidor local seguro para explorar archivos .md con índice al vuelo."""

from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
import re
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

MAX_FILE_BYTES = 1024 * 1024  # 1 MB para Markdown
MAX_ASSET_BYTES = 5 * 1024 * 1024  # 5 MB para imágenes locales
MAX_DEPTH = 6
MAX_FILES_PER_PROJECT = 400
ALLOWED_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

TASK_DONE_RE = re.compile(r"^\s*[-*]\s+\[[xX]\]\s+")
TASK_PENDING_RE = re.compile(r"^\s*[-*]\s+\[\s\]\s+")
FINDING_OPEN_RE = re.compile(r"^\s*-\s*\*\*Estado:\*\*\s*Abierto\b", re.IGNORECASE)
FINDING_PROGRESS_RE = re.compile(r"^\s*-\s*\*\*Estado:\*\*\s*En\s+curso\b", re.IGNORECASE)

CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("plan", ("working-in-progress", "plan", "roadmap", "todo", "status", "avance", "backlog")),
    ("req", ("req", "requisito", "spec", "funcional")),
    ("decision", ("adr", "decision", "arquitectura", "architecture")),
    ("finding", ("hallazgo", "audit", "security", "amenaza", "vulnerab")),
    ("process", ("manual", "proceso", "operations", "runbook", "despliegue", "incidente", "guia")),
]

IGNORED_DIRS = {
    ".git",
    ".git_",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    ".venv",
    "venv",
    "node_modules",
    "target",
    "build",
    "dist",
    "__pycache__",
}

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)
CSRF_HEADER_NAME = "X-Requested-With"
CSRF_HEADER_VALUE = "LindeCode-MD-Reader"
MAX_JSON_BODY_BYTES = 16 * 1024
_PICKER_LOCK = threading.Lock()


def default_config_path() -> Path:
    """Devuelve la ruta local del archivo de configuración de usuario (raíces recientes)."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "LindeCode" / "md-reader" / "config.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "lindecode-md-reader" / "config.json"


def load_saved_roots(config_path: Path | None = None) -> list[Path]:
    """Carga las carpetas raíz guardadas previamente si siguen existiendo."""
    target = config_path or default_config_path()
    if not target.is_file():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw_roots = payload.get("roots") if isinstance(payload, dict) else None
    if not isinstance(raw_roots, list):
        return []
    valid: list[Path] = []
    for entry in raw_roots:
        if not isinstance(entry, str) or not entry.strip() or "\x00" in entry:
            continue
        resolved = Path(entry).expanduser().resolve()
        if resolved.is_dir() and resolved not in valid:
            valid.append(resolved)
    return valid


def save_roots(roots: list[Path], config_path: Path | None = None) -> None:
    """Persiste las carpetas raíz seleccionadas en la configuración local del usuario."""
    target = config_path or default_config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {"roots": [str(r.resolve()) for r in roots]}
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def can_pick_directory_native() -> bool:
    """Indica si el entorno cuenta con tkinter para abrir el selector nativo de carpetas."""
    return importlib.util.find_spec("tkinter") is not None


def pick_directory_native(initial_dir: Path | None = None) -> Path | None:
    """Abre el diálogo nativo del sistema operativo para elegir una carpeta raíz."""
    if not can_pick_directory_native():
        return None
    with _PICKER_LOCK:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            root.update()
            selected = filedialog.askdirectory(
                parent=root,
                title="Selecciona la carpeta de proyectos — LindeCode MD Reader",
                initialdir=str(initial_dir) if initial_dir and initial_dir.is_dir() else str(Path.home()),
                mustexist=True,
            )
            root.destroy()
        except Exception:
            return None
    if not selected:
        return None
    resolved = Path(selected).expanduser().resolve()
    return resolved if resolved.is_dir() else None


class MarkdownCatalog:
    """Escanea raíces autorizadas y entrega índice/contenido .md con defensa anti-traversal."""

    def __init__(self, roots: list[Path], max_file_bytes: int = MAX_FILE_BYTES) -> None:
        self._lock = threading.RLock()
        self.roots: list[Path] = []
        self.max_file_bytes = max_file_bytes
        self.set_roots(roots)

    def get_roots(self) -> list[Path]:
        with self._lock:
            return list(self.roots)

    def set_roots(self, roots: list[Path]) -> list[Path]:
        cleaned: list[Path] = []
        for root in roots:
            resolved = root.expanduser().resolve()
            if resolved.is_dir() and resolved not in cleaned:
                cleaned.append(resolved)
        with self._lock:
            self.roots = cleaned
            return list(self.roots)

    def add_root(self, root: Path) -> list[Path]:
        resolved = root.expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError("La carpeta seleccionada no existe.")
        with self._lock:
            if resolved not in self.roots:
                self.roots.append(resolved)
            return list(self.roots)

    def discover_projects(self) -> dict[str, Path]:
        projects: dict[str, Path] = {}
        for root in self.get_roots():
            child_projects: list[Path] = []
            if not (root / ".git").exists():
                for child in sorted(self._safe_iterdir(root), key=lambda p: p.name.lower()):
                    if not child.is_dir() or self._is_ignored_dir(child.name):
                        continue
                    resolved_child = child.resolve()
                    if resolved_child.is_relative_to(root) and self._contains_markdown(resolved_child):
                        child_projects.append(resolved_child)

            if child_projects:
                for proj in child_projects:
                    projects[self._unique_key(projects, proj.name)] = proj
            elif self._contains_markdown(root):
                projects[self._unique_key(projects, root.name)] = root
        return projects

    def build_index(self) -> dict[str, Any]:
        projects_map = self.discover_projects()
        result_projects: list[dict[str, Any]] = []
        for project_id, project_dir in projects_map.items():
            docs, summary = self._scan_project(project_dir)
            if docs:
                result_projects.append({
                    "id": project_id,
                    "name": project_dir.name,
                    "count": len(docs),
                    "summary": summary,
                    "docs": docs,
                })
        return {"projects": result_projects}

    def read_document(self, project_id: str, raw_relative_path: str) -> str:
        projects_map = self.discover_projects()
        if project_id not in projects_map:
            raise FileNotFoundError("Proyecto no autorizado o inexistente.")

        rel_path = self._validate_relative_path(raw_relative_path)
        project_root = projects_map[project_id].resolve()
        candidate = (project_root / rel_path).resolve()

        if not candidate.is_relative_to(project_root):
            raise ValueError("Ruta fuera del proyecto permitido.")
        if not candidate.is_file() or candidate.suffix.lower() != ".md":
            raise FileNotFoundError("Documento no encontrado.")
        if candidate.stat().st_size > self.max_file_bytes:
            raise OverflowError("El archivo excede el tamaño máximo permitido.")

        return candidate.read_text(encoding="utf-8", errors="replace")

    def read_asset(self, project_id: str, raw_relative_path: str) -> tuple[bytes, str]:
        projects_map = self.discover_projects()
        if project_id not in projects_map:
            raise FileNotFoundError("Proyecto no autorizado o inexistente.")

        rel_path = self._validate_relative_asset_path(raw_relative_path)
        project_root = projects_map[project_id].resolve()
        candidate = (project_root / rel_path).resolve()

        if not candidate.is_relative_to(project_root):
            raise ValueError("Ruta de imagen fuera del proyecto permitido.")
        ext = candidate.suffix.lower()
        if not candidate.is_file() or ext not in ALLOWED_IMAGE_TYPES:
            raise FileNotFoundError("Imagen no encontrada.")
        if candidate.stat().st_size > MAX_ASSET_BYTES:
            raise OverflowError("La imagen excede el tamaño máximo permitido.")

        return candidate.read_bytes(), ALLOWED_IMAGE_TYPES[ext]

    @staticmethod
    def _validate_relative_asset_path(raw_path: str) -> str:
        if not raw_path or not raw_path.strip():
            raise ValueError("La ruta es obligatoria.")
        cleaned = raw_path.strip()
        if "\x00" in cleaned or "\\" in cleaned or cleaned.startswith("/") or ":" in cleaned:
            raise ValueError("Ruta inválida.")
        ext = Path(cleaned).suffix.lower()
        if ext not in ALLOWED_IMAGE_TYPES:
            raise ValueError("Tipo de imagen no permitido.")
        for part in cleaned.split("/"):
            if not part or part in {".", ".."} or part.startswith(".") or part.lower() in IGNORED_DIRS:
                raise ValueError("Segmento de ruta no permitido.")
        return cleaned

    @staticmethod
    def _validate_relative_path(raw_path: str) -> str:
        if not raw_path or not raw_path.strip():
            raise ValueError("La ruta es obligatoria.")
        cleaned = raw_path.strip()
        if "\x00" in cleaned or "\\" in cleaned or cleaned.startswith("/") or ":" in cleaned:
            raise ValueError("Ruta inválida.")
        if not cleaned.lower().endswith(".md"):
            raise ValueError("Solo se permiten archivos .md.")
        parts = cleaned.split("/")
        for part in parts:
            if not part or part in {".", ".."} or part.startswith(".") or part.lower() in IGNORED_DIRS:
                raise ValueError("Segmento de ruta no permitido.")
        return cleaned

    def _scan_project(self, project_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        docs: list[dict[str, Any]] = []
        categories: dict[str, int] = {"plan": 0, "req": 0, "decision": 0, "process": 0, "finding": 0}
        total_done = 0
        total_pending = 0
        open_findings = 0
        in_progress_findings = 0
        pending_files: list[dict[str, Any]] = []

        base_depth = len(project_root.parts)
        for current_root, dirs, files in os.walk(project_root, followlinks=False):
            current_path = Path(current_root)
            depth = len(current_path.parts) - base_depth
            dirs[:] = sorted(
                d for d in dirs if not self._is_ignored_dir(d) and depth < MAX_DEPTH
            )
            for filename in sorted(files, key=str.lower):
                if not filename.lower().endswith(".md"):
                    continue
                file_path = (current_path / filename).resolve()
                if not file_path.is_relative_to(project_root) or not file_path.is_file():
                    continue
                try:
                    size = file_path.stat().st_size
                except OSError:
                    continue
                if size > self.max_file_bytes:
                    continue
                rel = file_path.relative_to(project_root).as_posix()
                group = rel.split("/", 1)[0] if "/" in rel else "Raíz"
                kind = self._classify_doc(rel)
                if kind in categories:
                    categories[kind] += 1
                title, done, pending, f_open, f_prog = self._analyze_markdown(file_path, rel, kind == "finding")
                total_done += done
                total_pending += pending
                open_findings += f_open
                in_progress_findings += f_prog
                if pending > 0:
                    pending_files.append({"path": rel, "title": title, "pending": pending, "done": done})
                docs.append({
                    "path": rel,
                    "title": title,
                    "group": group,
                    "kind": kind,
                    "tasksDone": done,
                    "tasksPending": pending,
                    "sizeBytes": size,
                })
                if len(docs) >= MAX_FILES_PER_PROJECT:
                    break
            if len(docs) >= MAX_FILES_PER_PROJECT:
                break

        pending_files.sort(key=lambda item: (-item["pending"], item["path"]))
        total_tasks = total_done + total_pending
        progress_pct = round((total_done / total_tasks) * 100) if total_tasks > 0 else None
        summary = {
            "tasksDone": total_done,
            "tasksPending": total_pending,
            "progressPct": progress_pct,
            "openFindings": open_findings,
            "inProgressFindings": in_progress_findings,
            "categories": {k: v for k, v in categories.items() if v > 0},
            "pendingFiles": pending_files[:5],
        }
        return docs, summary

    @staticmethod
    def _classify_doc(rel_path: str) -> str:
        lower = rel_path.lower()
        for kind, keywords in CATEGORY_RULES:
            if any(kw in lower for kw in keywords):
                return kind
        return "general"

    @staticmethod
    def _analyze_markdown(file_path: Path, fallback: str, scan_findings: bool) -> tuple[str, int, int, int, int]:
        title = fallback.rsplit("/", 1)[-1][:-3]
        found_title = False
        done = 0
        pending = 0
        f_open = 0
        f_prog = 0
        in_fence = False
        try:
            with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                for line_no, line in enumerate(handle):
                    stripped = line.strip()
                    if stripped.startswith("```"):
                        in_fence = not in_fence
                        continue
                    if in_fence:
                        continue
                    if not found_title and line_no < 25 and stripped.startswith("# "):
                        heading = stripped[2:].strip()
                        if heading:
                            title = heading
                            found_title = True
                    if TASK_DONE_RE.match(line):
                        done += 1
                    elif TASK_PENDING_RE.match(line):
                        pending += 1
                    elif scan_findings:
                        if FINDING_OPEN_RE.match(line):
                            f_open += 1
                        elif FINDING_PROGRESS_RE.match(line):
                            f_prog += 1
        except OSError:
            pass
        return title, done, pending, f_open, f_prog

    def _contains_markdown(self, directory: Path) -> bool:
        base_depth = len(directory.parts)
        for current_root, dirs, files in os.walk(directory, followlinks=False):
            depth = len(Path(current_root).parts) - base_depth
            dirs[:] = [d for d in dirs if not self._is_ignored_dir(d) and depth < 3]
            if any(f.lower().endswith(".md") for f in files):
                return True
        return False

    @staticmethod
    def _extract_title(file_path: Path, fallback: str) -> str:
        try:
            with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                for _ in range(20):
                    line = handle.readline()
                    if not line:
                        break
                    stripped = line.strip()
                    if stripped.startswith("# "):
                        heading = stripped[2:].strip()
                        if heading:
                            return heading
        except OSError:
            pass
        return fallback.rsplit("/", 1)[-1][:-3]

    @staticmethod
    def _is_ignored_dir(name: str) -> bool:
        lower = name.lower()
        return name.startswith(".") or lower in IGNORED_DIRS

    @staticmethod
    def _safe_iterdir(directory: Path) -> list[Path]:
        try:
            return list(directory.iterdir())
        except OSError:
            return []

    @staticmethod
    def _unique_key(existing: dict[str, Path], name: str) -> str:
        key = name
        counter = 2
        while key in existing:
            key = f"{name}-{counter}"
            counter += 1
        return key


def create_handler(
    catalog: MarkdownCatalog,
    web_dir: Path,
    persist_roots: bool = True,
    config_path: Path | None = None,
) -> type[BaseHTTPRequestHandler]:
    resolved_web = web_dir.resolve()

    class ReaderHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/index":
                self._send_json(HTTPStatus.OK, catalog.build_index())
                return
            if parsed.path == "/api/roots":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "roots": [str(r) for r in catalog.get_roots()],
                        "canPickNative": can_pick_directory_native(),
                    },
                )
                return
            if parsed.path == "/api/doc":
                params = parse_qs(parsed.query)
                project = (params.get("project") or [""])[0]
                rel_path = (params.get("path") or [""])[0]
                try:
                    content = catalog.read_document(project, rel_path)
                    self._send_bytes(HTTPStatus.OK, content.encode("utf-8"), "text/markdown; charset=utf-8")
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_PATH"})
                except OverflowError:
                    self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "FILE_TOO_LARGE"})
                except FileNotFoundError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
                return
            if parsed.path == "/api/asset":
                params = parse_qs(parsed.query)
                project = (params.get("project") or [""])[0]
                rel_path = (params.get("path") or [""])[0]
                try:
                    data, mime = catalog.read_asset(project, rel_path)
                    extra_csp = "sandbox" if mime == "image/svg+xml" else CSP_HEADER
                    self._send_bytes(HTTPStatus.OK, data, mime, csp=extra_csp)
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_PATH"})
                except OverflowError:
                    self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "FILE_TOO_LARGE"})
                except FileNotFoundError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
                return
            self._serve_static(parsed.path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path not in {"/api/roots", "/api/roots/pick"}:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
                return
            if not self._is_same_origin_local_request():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "FORBIDDEN_ORIGIN"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_JSON"})
                return

            if parsed.path == "/api/roots/pick":
                mode = str(body.get("mode", "replace")).strip().lower()
                if mode not in {"replace", "add"}:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_MODE"})
                    return
                current = catalog.get_roots()
                initial = current[0] if current else Path.cwd()
                chosen = pick_directory_native(initial)
                if chosen is None:
                    self._send_json(
                        HTTPStatus.OK,
                        {"cancelled": True, "roots": [str(r) for r in current]},
                    )
                    return
                updated = catalog.add_root(chosen) if mode == "add" else catalog.set_roots([chosen])
                if persist_roots:
                    save_roots(updated, config_path=config_path)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "cancelled": False,
                        "roots": [str(r) for r in updated],
                        "index": catalog.build_index(),
                    },
                )
                return

            raw_roots = body.get("roots")
            if not isinstance(raw_roots, list) or not raw_roots:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "ROOTS_REQUIRED"})
                return
            validated: list[Path] = []
            for entry in raw_roots:
                if not isinstance(entry, str) or not entry.strip() or "\x00" in entry:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_ROOT"})
                    return
                candidate = Path(entry.strip()).expanduser().resolve()
                if not candidate.is_dir():
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "ROOT_NOT_FOUND"})
                    return
                if candidate not in validated:
                    validated.append(candidate)
            updated = catalog.set_roots(validated)
            if persist_roots:
                save_roots(updated, config_path=config_path)
            self._send_json(
                HTTPStatus.OK,
                {"roots": [str(r) for r in updated], "index": catalog.build_index()},
            )

        def _is_same_origin_local_request(self) -> bool:
            if self.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE:
                return False
            origin = self.headers.get("Origin")
            if origin:
                parsed_origin = urlparse(origin)
                if parsed_origin.scheme != "http" or parsed_origin.hostname not in {"127.0.0.1", "localhost"}:
                    return False
            return True

        def _read_json_body(self) -> dict[str, Any] | None:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                return None
            if length < 0 or length > MAX_JSON_BODY_BYTES:
                return None
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None
            return data if isinstance(data, dict) else None

        def _serve_static(self, raw_path: str) -> None:
            rel = "index.html" if raw_path in {"", "/"} else raw_path.lstrip("/")
            if "\x00" in rel or "\\" in rel or ".." in rel.split("/"):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "INVALID_PATH"})
                return
            target = (resolved_web / rel).resolve()
            if not target.is_relative_to(resolved_web) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
                return
            mime, _ = mimetypes.guess_type(str(target))
            content_type = mime or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type += "; charset=utf-8"
            self._send_bytes(HTTPStatus.OK, target.read_bytes(), content_type)

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, body, "application/json; charset=utf-8")

        def _send_bytes(self, status: HTTPStatus, body: bytes, content_type: str, csp: str = CSP_HEADER) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    return ReaderHandler


def resolve_web_dir() -> Path:
    """Resuelve la carpeta de activos web tanto en ejecución normal como empaquetada (PyInstaller)."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    base_dir = Path(bundle_root) if bundle_root else Path(__file__).resolve().parent
    return base_dir / "web"


def bind_http_server(
    handler_cls: type[BaseHTTPRequestHandler],
    requested_port: int,
    allow_fallback: bool = True,
) -> tuple[ThreadingHTTPServer, int]:
    """Enlaza el servidor exclusivamente en 127.0.0.1; si el puerto por defecto está ocupado, busca uno libre."""
    ports_to_try = [requested_port]
    if allow_fallback and requested_port > 0:
        ports_to_try.extend(range(requested_port + 1, min(requested_port + 35, 65535)))

    last_error: OSError | None = None
    for candidate_port in ports_to_try:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate_port), handler_cls)
            return server, int(server.server_address[1])
        except OSError as exc:
            last_error = exc
            if not allow_fallback:
                raise
    assert last_error is not None
    raise last_error


def main() -> None:
    is_frozen = bool(getattr(sys, "frozen", False))
    parser = argparse.ArgumentParser(description="LindeCode MD Reader (local, 127.0.0.1)")
    parser.add_argument("--roots", nargs="+", default=None, help="Carpetas raíz permitidas")
    parser.add_argument("--port", type=int, default=None, help="Puerto local (default: 8765 o siguiente libre)")
    parser.add_argument(
        "--pick",
        action="store_true",
        help="Abrir selector gráfico de carpeta raíz antes de iniciar el servidor",
    )
    parser.add_argument(
        "--open",
        dest="open_browser",
        action="store_true",
        default=is_frozen,
        help="Abrir el navegador automáticamente al iniciar (activo por defecto en el ejecutable .exe)",
    )
    parser.add_argument(
        "--no-browser",
        dest="open_browser",
        action="store_false",
        help="No abrir el navegador automáticamente",
    )
    args = parser.parse_args()

    initial_roots: list[Path]
    if args.roots:
        initial_roots = [Path(r) for r in args.roots]
    elif args.pick:
        chosen = pick_directory_native(Path.cwd())
        initial_roots = [chosen] if chosen else (load_saved_roots() or [Path.cwd()])
        if chosen:
            save_roots(initial_roots)
    else:
        saved = load_saved_roots()
        if saved:
            initial_roots = saved
        elif is_frozen and can_pick_directory_native():
            chosen = pick_directory_native(Path.cwd())
            initial_roots = [chosen] if chosen else [Path.cwd()]
            if chosen:
                save_roots(initial_roots)
        else:
            initial_roots = [Path.cwd()]

    requested_port = 8765 if args.port is None else args.port
    allow_fallback = args.port is None

    web_dir = resolve_web_dir()
    catalog = MarkdownCatalog(initial_roots)
    server, actual_port = bind_http_server(create_handler(catalog, web_dir), requested_port, allow_fallback=allow_fallback)
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"LindeCode MD Reader activo en {url} (Ctrl+C para detener)")
    if args.open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
