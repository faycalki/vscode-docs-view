"""Check how the indexer chooses names, using a small package written for the test."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "reference/scripts/build_index.py"
spec = importlib.util.spec_from_file_location("build_index", SCRIPT)
build_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_index)

FILES = {
    "__init__.py": """
        from .layers.dense import Dense
        from .layers.base import Layer
        from ._private import helper
        __all__ = ["Dense", "Layer"]
        def left_out():
            '''Missing from __all__.'''
        """,
    "_private.py": "class Shared:\n    def shared(self, x):\n        '''Shared.'''\ndef helper(): pass\n",
    "layers/__init__.py": "",
    "layers/base.py": """
        class Layer:
            '''A layer.'''
            def save(self, path):
                '''Save it.'''
        """,
    "layers/dense.py": """
        from .base import Layer
        from .._private import Shared
        class Dense(Shared, Layer):
            '''A dense layer.'''
            def call(self, x, *, scale=1):
                '''Run it.'''
        """,
    "kinds.py": """
        import enum
        class Filter(enum.IntEnum):
            '''How to resample.'''
            NEAREST = 0
            BOX = 4
        NEAREST, BOX = 0, 4
        """,
    "broken.py": "raise RuntimeError('optional dependency')",
    "tests/__init__.py": "raise SystemExit('tests must not be imported')",
}


class PackageIndex(unittest.TestCase):
    def test_public_names_aliases_and_members(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, source in FILES.items():
                path = Path(folder) / "shelfdemo" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(build_index.inspect.cleandoc(source))
            sys.path.insert(0, folder)
            self.addCleanup(sys.path.remove, folder)
            build_index.MODULES["shelfdemo"] = "shelfdemo shelfdemo.**"
            pack = build_index.Pack("shelfdemo", {})
            pack.package(build_index.MODULES["shelfdemo"].split())
        self.assertEqual(set(pack.rows), {
            "shelfdemo", "shelfdemo.left_out", "shelfdemo.Dense", "shelfdemo.Dense.call",
            "shelfdemo.Dense.shared", "shelfdemo.Layer", "shelfdemo.Layer.save", "shelfdemo.kinds",
            "shelfdemo.kinds.Filter",            "shelfdemo.kinds.Filter.NEAREST", "shelfdemo.kinds.Filter.BOX"})
        self.assertEqual(pack.aliases["shelfdemo.kinds.BOX"], "shelfdemo.kinds.Filter.BOX")
        self.assertEqual(pack.rows["shelfdemo.Dense.call"][1], "shelfdemo.Dense.call(x, *, scale=1)")
        self.assertEqual(pack.rows["shelfdemo.Dense"][7], ["shelfdemo.Layer"])
        self.assertEqual(pack.aliases["shelfdemo.layers.dense.Dense"], "shelfdemo.Dense")
        self.assertEqual(pack.missing, ["shelfdemo.broken (RuntimeError)"])

    def test_code_that_cannot_be_imported_is_read_from_its_source(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / "shelfsource"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "spark.py").write_text(
                "import a_missing_package\nclass Model(a_missing_package.Base):\n    '''A model.'''\n"
                "    def fit(self, data, *, epochs=1):\n        '''Train it.'''\n")
            sys.path.insert(0, folder)
            self.addCleanup(sys.path.remove, folder)
            source = build_index.Source(["shelfsource"])
        module, node = source.anywhere("Model")
        self.assertEqual((module, build_index.ast.get_docstring(node)), ("shelfsource.spark", "A model."))
        self.assertEqual(build_index.written_signature(node.body[1], method=True), "(data, *, epochs=1)")

    def test_opencv_comments_become_sections(self):
        doc = build_index.opencv_doc(
            "blur(src, k) -> dst\n.   @brief Blurs an image.\n.   \n.   @param src input image\n"
            ".   of any depth\n.   @param k kernel size\n.   @return the result")
        self.assertIn("Blurs an image.", doc)
        self.assertIn("Args:\n    src: input image\n        of any depth\n    k: kernel size", doc)
        self.assertIn("Returns:\n    the result", doc)


if __name__ == "__main__":
    unittest.main()
