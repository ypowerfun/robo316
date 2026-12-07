"""Instalador separado para Windows 7 SP1 x64 (Python 3.8.10)."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN7 = ROOT / "instalador" / "win7"


class InstaladorWindows7(unittest.TestCase):
    def test_somente_windows_7(self):
        iss = (WIN7 / "Pedido316-Win7.iss").read_text(encoding="utf-8-sig")
        self.assertIn("MinVersion=6.1sp1", iss)
        self.assertIn("OnlyBelowVersion=6.2", iss)
        self.assertIn("SetDefaultDllDirectories", iss)  # KB2533623 conferida antes de instalar.
        main = (ROOT / "instalador" / "Pedido316.iss").read_text(encoding="utf-8-sig")
        self.assertIn("MinVersion=10.0", main)  # O instalador do Windows 10/11 não muda.
        self.assertNotEqual(re.search(r"AppId=(\S+)", iss)[1], re.search(r"AppId=(\S+)", main)[1])

    def test_arquivos_referenciados_existem(self):
        iss = (WIN7 / "Pedido316-Win7.iss").read_text(encoding="utf-8-sig")
        for name in re.findall(r'Source: "\{#Win7\}\\([^"*]+)"', iss):
            if not name.startswith(("runtime", "pacotes")):  # Gerados por preparar-win7.ps1.
                self.assertTrue((WIN7 / name).is_file(), name)
        self.assertTrue((ROOT / "Calibrar 316.cmd").is_file())

    def test_compila_tambem_na_pasta_do_zip(self):
        # O ZIP de atualização não traz config.json nem workflow_316.json: o .iss usa o
        # aplicativo instalado neste computador ou os padrões de instalador\padrao.
        import json
        iss = (WIN7 / "Pedido316-Win7.iss").read_text(encoding="utf-8-sig")
        self.assertIn('Source: "{#ConfigDir}\\config.json"', iss)
        self.assertIn('Source: "{#WorkflowDir}\\workflow_316.json"', iss)
        for name in ("config.json", "workflow_316.json"):
            default = json.loads((ROOT / "instalador/padrao" / name).read_text(encoding="utf-8"))
            current = json.loads((ROOT / name).read_text(encoding="utf-8"))
            self.assertEqual(set(default), set(current), name)

    def test_bibliotecas_fixadas_para_python_38(self):
        pins = dict(re.findall(r"^([A-Za-z0-9_.-]+)==(\S+)", (WIN7 / "requirements-win7.txt").read_text(),
                               re.M))
        from instalador.verificar import MODULES
        for package in {re.split(r"[<>=;]", v)[0].strip() for v in MODULES.values()}:
            self.assertIn(package.lower(), {p.lower() for p in pins}, package)
        # Versões posteriores usam Rust 1.78+, sem suporte ao Windows 7.
        self.assertEqual(pins["cryptography"], "42.0.8")
        self.assertEqual(pins["Pillow"], "10.4.0")

    def test_codigo_aceito_pelo_python_38(self):
        # Anotações modernas só com "from __future__ import annotations"; sem APIs 3.9+.
        for path in list(ROOT.glob("*.py")) + [ROOT / "windows/iniciar.pyw", WIN7 / "conferir-win7.py"]:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, feature_version=(3, 8))
            future = any(isinstance(n, ast.ImportFrom) and n.module == "__future__" for n in tree.body)
            annotations = [n.annotation for n in ast.walk(tree) if isinstance(n, (ast.AnnAssign, ast.arg))
                           and getattr(n, "annotation", None) is not None]
            modern = [ast.dump(a) for a in annotations
                      if isinstance(a, ast.Subscript) and isinstance(a.value, ast.Name)
                      and a.value.id in ("list", "dict", "tuple", "set")
                      or isinstance(a, ast.BinOp)]
            self.assertTrue(future or not modern, f"{path.name}: {modern}")
            self.assertNotIn(".is_relative_to(", source, path.name)
            self.assertNotIn(".removeprefix(", source, path.name)


if __name__ == "__main__":
    unittest.main()
