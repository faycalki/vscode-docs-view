"""Check the conversion of project documentation, using a stand-in for a real project."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from documented_names import declarations, standard_library
import guide_markdown as gm


def page(key="torch"):
    names = {"torch.nn.Linear", "torch.nn"}
    project = SimpleNamespace(
        key=key, root="torch", modules=["torch.nn"], raw="https://example.org/raw/",
        titles={"notes/cuda": "CUDA semantics"}, labels={"cuda-memory": ("notes/cuda", "Memory management")},
        find=lambda name: name if name in names else None,
        version="2.16.0", locate=lambda path: "notes/cuda" if path.startswith("docs/notes/cuda") else None)
    return gm.Page(project, "notes/autograd", "docs/notes/autograd.md")


class GuideMarkdownTest(unittest.TestCase):
    def convert(self, text, key="torch"):
        return gm.markdown_blocks(text, page(key), "pandoc")

    def test_references_become_links(self):
        made = self.convert("Use {class}`~torch.nn.Linear`, {func}`gone`, {ref}`cuda-memory` and [this](cuda.md#x).")
        self.assertIn('<a href="ref:torch.nn.Linear"><code>Linear</code></a>', made)
        self.assertIn("<code>gone</code>", made)
        self.assertIn('<a href="doc:torch:notes/cuda#memory-management">Memory management</a>', made)
        self.assertIn('<a href="doc:torch:notes/cuda#x">this</a>', made)

    def test_formulas_are_set_apart_from_prices_and_code(self):
        made = self.convert("Given $a_1$ and `$b$`, pay $5 or $6.\n\n$$\nQ_\\text{min}\n$$")
        self.assertIn(gm.INLINE_MATH.format("a_1"), made)
        self.assertIn("`$b$`", made)
        self.assertIn("pay $5 or $6.", made)
        self.assertIn(gm.DISPLAY_MATH.format("Q_\\text{min}"), made)

    def test_code_is_left_alone_and_notes_become_quotes(self):
        made = self.convert("```python\nx = '{class}`y`'  # $z$\n```\n\n:::{note}\nMind {class}`torch.nn.Linear`.\n:::")
        self.assertIn("x = '{class}`y`'  # $z$", made)
        self.assertIn("> **Note**", made)
        self.assertIn('> Mind <a href="ref:torch.nn.Linear">', made)

    def test_headings_keep_the_ids_that_links_use(self):
        self.assertIn('## Pipelines <a data-anchor="models"></a>', self.convert('## Pipelines {id="models"}'))
        self.assertIn('## Usage <a data-anchor="use-it"></a>', self.convert("## Usage[[use-it]]"))

    def rst(self, text, key="torch"):
        """What pandoc receives, which is all of the conversion that this repository does itself."""
        with patch.object(gm, "to_markdown", lambda text, *_: SimpleNamespace(returncode=0, stdout=text)):
            return gm.from_rst(text, page(key), "pandoc")

    def test_python_sessions_stay_code(self):
        self.assertIn(".. code-block:: python\n\n      >>> f(1)\n      2", self.rst("- One\n\n   >>> f(1)\n   2\n"))
        self.assertIn("  .. code-block:: python\n\n     >>> g()", self.rst("  A paragraph.\n\n  >>> g()\n"))
        sample = "The class::\n\n    class Dog:\n\n        tricks = []\n\n    >>> Dog().tricks\n    []\n"
        self.assertNotIn("code-block", self.rst(sample))
        plot = self.rst(".. code-block:: python\n\n   x = 1\n\n   >>> x\n   1\n")
        self.assertEqual(plot.count("code-block"), 1)

    def test_names_between_bars_are_filled_in(self):
        made = self.rst(".. |flag| replace:: Open\n   for reading\n\nPyTorch |version|, |flag|, a |b| c\n")
        self.assertIn("PyTorch 2.16.0, Open for reading, a |b| c", made)
        self.assertNotIn("##SUBST##", self.rst("The [\\|the\\|](##SUBST##|the|) word"))

    def test_cards_and_raw_html_keep_their_words(self):
        cards = self.rst(".. customcarditem::\n   :header: Scale up\n   :card_description: Use more devices.\n   :link: https://example.org\n")
        self.assertIn("* `Scale up <https://example.org>`__: Use more devices.", cards)
        self.assertEqual(gm.web_text(["<div class='x'><script>var a;</script>", "<p>Three words here, and more</p></div>"]),
                         ["<p>Three words here, and more</p>"])

    def test_pictures_point_at_the_tagged_repository(self):
        self.assertIn('<img src="https://example.org/raw/docs/notes/plot.png" alt="A plot">', self.convert("![A plot](plot.png)"))

    def test_mentions_count_symbols_in_code(self):
        current = page()
        gm.code_mentions("``` python\nimport torch\nlayer = torch.nn.Linear(2, 3)\n```", current)
        self.assertIn("torch.nn.Linear", current.mentions)

    def test_every_declared_name_is_listed_with_its_module(self):
        text = ".. currentmodule:: lib.optim\n\n.. autosummary::\n   :toctree: made\n\n   Adam\n   ~lib.optim.SGD\n\nText\n\n" \
               ".. autoclass:: Lion(params)\n\n```{eval-rst}\n.. attribute:: Lion.state\n```\n\n[[autodoc]] lib.Trainer\n"
        self.assertEqual(list(declarations(text, "lib")), [
            ("lib.optim.Adam", "autosummary"), ("lib.optim.SGD", "autosummary"), ("lib.optim.Lion", "autoclass"),
            ("lib.optim.Lion.state", "attribute"), ("lib.Trainer", "autodoc")])

    def test_the_library_reference_lists_members_with_their_class(self):
        text = (".. module:: socket\n\n.. data:: AF_UNIX\n          AF_INET\n\n.. class:: socket(family)\n\n"
                ".. method:: socket.recv(size)\n\n.. class:: Pool()\n\n   .. method:: join()\n   .. attribute:: size\n\n"
                ".. method:: hidden.run()\n")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "Doc" / "library").mkdir(parents=True)
            (Path(folder) / "Doc" / "library" / "socket.rst").write_text(text)
            self.assertEqual(standard_library(Path(folder)), {
                "socket.AF_UNIX": "constant", "socket.AF_INET": "constant", "socket.socket": "class", "socket.socket.recv": "method",
                "socket.Pool": "class", "socket.Pool.join": "method", "socket.Pool.size": "attribute"})

    def test_hand_written_api_text_gets_parameter_rows(self):
        spacy = gm.structure("Load it.\n\n| Name | Description |\n| --- | --- |\n| `name` | A name. <code>str</code> |\n"
                             "| _keyword-only_ | |\n| `vocab` | Shared. |\n| **RETURNS** | It. <code>Language</code> |\n")
        self.assertRegex(spacy, r'(?s)## Parameters.*data-params="name".*data-params="vocab".*## Returns')
        self.assertNotIn("keyword-only", spacy)
        wide = "| Name | A | B |\n| --- | --- | --- |\n| `x` | 1 | 2 |"
        self.assertEqual(gm.structure(wide), wide)
        catboost = gm.structure("## Parameters\n### X\n\n#### Description\n\nData.\n\n### eta\n\n#### Description\n\nRate.\n\n## Usage example\n\nx")
        self.assertRegex(catboost, r'(?s)data-params="X".*data-params="eta".*## Examples')
        pillow = gm.structure("Resize.\n\n- **param size**\n  The size.\n\n- **returns**\n  An image.\n")
        self.assertRegex(pillow, r'(?s)## Parameters.*data-params="size".*## Returns\n\nAn image\.')


if __name__ == "__main__":
    unittest.main()
