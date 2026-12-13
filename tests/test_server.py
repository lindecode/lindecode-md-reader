# Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT
import tempfile
import unittest
from pathlib import Path

from server import MarkdownCatalog


class MarkdownCatalogTest(unittest.TestCase):
    def test_discovers_projects_and_builds_index_on_the_fly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_a = root / "proyecto-a"
            proj_b = root / "proyecto-b"
            (proj_a / "docs").mkdir(parents=True)
            (proj_a / ".git").mkdir(parents=True)
            proj_b.mkdir(parents=True)

            (proj_a / "README.md").write_text("# Proyecto A\nIntro", encoding="utf-8")
            (proj_a / "docs" / "guia.md").write_text("# Guía A\nDetalle", encoding="utf-8")
            (proj_a / ".git" / "oculto.md").write_text("# Oculto", encoding="utf-8")
            (proj_a / "secret.env").write_text("TOKEN=123", encoding="utf-8")
            (proj_b / "README.md").write_text("# Proyecto B", encoding="utf-8")

            catalog = MarkdownCatalog([root])
            index = catalog.build_index()

            names = [p["name"] for p in index["projects"]]
            self.assertEqual(names, ["proyecto-a", "proyecto-b"])
            docs_a = index["projects"][0]["docs"]
            self.assertEqual([d["path"] for d in docs_a], ["README.md", "docs/guia.md"])
            self.assertEqual(docs_a[0]["title"], "Proyecto A")

    def test_reads_valid_markdown_and_blocks_traversal_or_non_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "demo"
            proj.mkdir()
            (proj / "README.md").write_text("# Demo", encoding="utf-8")
            (root / "fuera.md").write_text("# Fuera", encoding="utf-8")
            (proj / "clave.txt").write_text("secreto", encoding="utf-8")

            catalog = MarkdownCatalog([root], max_file_bytes=64)
            self.assertEqual(catalog.read_document("demo", "README.md"), "# Demo")

            for bad_path in ("../fuera.md", "sub/../../fuera.md", "/abs.md", "clave.txt", ".git/config.md", "a\\b.md"):
                with self.assertRaises(ValueError):
                    catalog.read_document("demo", bad_path)

            (proj / "grande.md").write_text("x" * 128, encoding="utf-8")
            with self.assertRaises(OverflowError):
                catalog.read_document("demo", "grande.md")

            with self.assertRaises(FileNotFoundError):
                catalog.read_document("inexistente", "README.md")

    def test_reads_valid_local_images_and_blocks_traversal_or_non_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "demo"
            (proj / "img").mkdir(parents=True)
            (proj / "README.md").write_text("# Demo\n![Logo](img/logo.png)", encoding="utf-8")
            (proj / "img" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            (proj / "img" / "script.js").write_text("alert(1)", encoding="utf-8")

            catalog = MarkdownCatalog([root])
            data, mime = catalog.read_asset("demo", "img/logo.png")
            self.assertEqual(mime, "image/png")
            self.assertTrue(data.startswith(b"\x89PNG"))

            for bad_asset in ("../fuera.png", "img/script.js", ".git/a.png", "/abs.png"):
                with self.assertRaises(ValueError):
                    catalog.read_asset("demo", bad_asset)

    def test_extracts_checklists_categories_and_open_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "central"
            (proj / "docs" / "security").mkdir(parents=True)
            (proj / "docs" / "working-in-progress").mkdir(parents=True)
            (proj / "docs" / "working-in-progress" / "plan.md").write_text(
                "# Plan\n- [x] Hecho 1\n- [x] Hecho 2\n- [ ] Pendiente 1\n```md\n- [ ] Ignorar en codigo\n```\n",
                encoding="utf-8",
            )
            (proj / "docs" / "security" / "hallazgos.md").write_text(
                "# Hallazgos\n- **Estado:** Abierto\n- **Estado:** En curso\n- **Estado:** Cerrado\n",
                encoding="utf-8",
            )
            (proj / "docs" / "adr-001-decisiones.md").write_text("# ADR 001", encoding="utf-8")

            catalog = MarkdownCatalog([root])
            index = catalog.build_index()
            summary = index["projects"][0]["summary"]

            self.assertEqual(summary["tasksDone"], 2)
            self.assertEqual(summary["tasksPending"], 1)
            self.assertEqual(summary["progressPct"], 67)
            self.assertEqual(summary["openFindings"], 1)
            self.assertEqual(summary["inProgressFindings"], 1)
            self.assertEqual(summary["categories"]["plan"], 1)
            self.assertEqual(summary["categories"]["finding"], 1)
            self.assertEqual(summary["categories"]["decision"], 1)
            self.assertEqual(summary["pendingFiles"][0]["path"], "docs/working-in-progress/plan.md")


if __name__ == "__main__":
    unittest.main()
