# /// script
# requires-python = ">=3.10"
# dependencies = ["pypandoc-binary==1.17", "pyyaml==6.0.3"]
# ///
"""Bundle the official guides and tutorials that go with the AI/ML references.

Needs Git, uv and network access to GitHub. Run it after scripts/refresh_reference.py, because
links to functions and classes are resolved against the API index. Projects that are not named
keep their current guides:

    uv run scripts/refresh_guides.py torch keras
"""
import argparse
import ast
from concurrent.futures import ProcessPoolExecutor
import functools
import gzip
import html
import importlib
import inspect
import itertools
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import warnings
import zipfile

import pypandoc
import yaml

from documented_names import documented, standard_library
import guide_markdown as gm

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "reference" / "bundled.zip"
CHUNK = 16
HF = "docs/source"
# key: repository, tag (None for the default branch), {folder: section title}, further folders to fetch
PROJECTS = {
    "python": ("python/cpython", "v3.12.14", {"Doc/library": "", "Doc/tutorial": "Tutorial", "Doc/howto": "How to",
                                                "Doc/reference": "Language reference", "Doc/faq": "FAQ",
                                                "Doc/using": "Setup and usage"}, ["Doc/includes"]),
    "numpy": ("numpy/numpy", "v2.3.5", {"doc/source": ""}, ["numpy/random/_examples"]),
    "pandas": ("pandas-dev/pandas", "v2.2.3", {"doc/source": ""}),
    "scipy": ("scipy/scipy", "v1.17.0", {"doc/source": ""}, ["scipy/optimize", "scipy/sparse/linalg"]),
    "sklearn": ("scikit-learn/scikit-learn", "1.8.0", {"doc": "", "examples": "Examples"}),
    "matplotlib": ("matplotlib/matplotlib", "v3.10.8", {"doc": "", "galleries/tutorials": "Tutorials",
                                                        "galleries/users_explain": "Using Matplotlib",
                                                        "galleries/plot_types": "Plot types",
                                                        "galleries/examples": "Examples"}),
    "seaborn": ("mwaskom/seaborn", "v0.13.2", {"doc": "", "doc/_tutorial": "Tutorial", "examples": "Examples"}),
    "torch": ("pytorch/pytorch", "v2.16.0", {"docs/source": ""}, ["test/cpp_extensions/open_registration_extension",
                                                        "test/distributed/local_tensor_tutorial_examples"]),
    "torch_tutorials": ("pytorch/tutorials", None, {"beginner_source": "Beginner", "intermediate_source": "Intermediate",
                                                  "advanced_source": "Advanced", "recipes_source": "Recipes",
                                                  "unstable_source": "Unstable features"}),
    "torchvision": ("pytorch/vision", "v0.29.2", {"docs/source": "", "gallery": "Examples"}),
    "torchaudio": ("pytorch/audio", "v2.11.1", {"docs/source": "", "examples/tutorials": "Tutorials"}),
    "lightning": ("Lightning-AI/pytorch-lightning", "2.6.6", {"docs/source-pytorch": "PyTorch Lightning",
                                                             "docs/source-fabric": "Fabric"}),
    "torchmetrics": ("Lightning-AI/torchmetrics", "v1.9.0", {"docs/source": ""}),
    "timm": ("huggingface/pytorch-image-models", "v1.0.32", {"hfdocs/source": ""}),
    "einops": ("arogozhnikov/einops", "v0.8.2", {"docs": ""}),
    "transformers": ("huggingface/transformers", "v5.27.1", {HF + "/en": ""}),
    "datasets": ("huggingface/datasets", "5.2.0", {HF: ""}),
    "tokenizers": ("huggingface/tokenizers", "v0.23.3", {"docs/source-doc-builder": ""}),
    "accelerate": ("huggingface/accelerate", "v1.16.0", {HF: ""}),
    "peft": ("huggingface/peft", "v0.22.0", {HF: ""}),
    "diffusers": ("huggingface/diffusers", "v0.43.0", {HF + "/en": ""}),
    "huggingface_hub": ("huggingface/huggingface_hub", "v2.8.0", {HF + "/en": ""}),
    "safetensors": ("huggingface/safetensors", "v0.8.0", {HF: ""}),
    "evaluate": ("huggingface/evaluate", "v0.4.6", {HF: "", "metrics": "Metrics", "measurements": "Measurements",
                                                     "comparisons": "Comparisons"}),
    "trl": ("huggingface/trl", "v1.20.0", {HF: ""}),
    "sentence_transformers": ("huggingface/sentence-transformers", "v6.3.0", {"docs": "", "examples": "Examples"}),
    "tensorflow": ("tensorflow/docs", None, {"site/en/guide": "Guide", "site/en/tutorials": "Tutorials"}),
    "keras": ("keras-team/keras-io", None, {"guides/md": "Guides", "examples": "Examples",
                                          "templates/getting_started": "Getting started", "templates/api": "API"},
              ["scripts"]),
    "jax": ("jax-ml/jax", "jax-v0.12.1", {"docs": ""}),
    "flax": ("google/flax", "v0.12.12", {"docs_nnx": "NNX", "docs": "Linen"}),
    "optax": ("google-deepmind/optax", "v0.2.9", {"docs": "", "examples": "Examples"}),
    "xgboost": ("dmlc/xgboost", "v3.5.0", {"doc": "", "demo/guide-python": "Examples", "demo/dask": "Examples/dask",
                                           "demo/aft_survival": "Examples/survival"}),
    "lightgbm": ("lightgbm-org/LightGBM", "v4.7.0", {"docs": ""}),
    "catboost": ("catboost/catboost", "v1.2.10", {"catboost/docs/en": ""}),
    "statsmodels": ("statsmodels/statsmodels", "v0.15.0", {"docs/source": "", "examples/notebooks": "Examples"}),
    "imblearn": ("scikit-learn-contrib/imbalanced-learn", "0.14.2", {"doc": "", "examples": "Examples"}),
    "optuna": ("optuna/optuna", "v5.1.0", {"docs/source": "", "tutorial": "Tutorial"}),
    "shap": ("shap/shap", "v0.54.1", {"docs": "", "notebooks": "Examples"}),
    "umap": ("lmcinnes/umap", "release-0.6.1", {"doc": ""}),
    # The NLTK website is under a license that forbids changed copies. These how-tos are part of the package.
    "nltk": ("nltk/nltk", "v3.10.4", {"nltk/test": "How to"}),
    "spacy": ("explosion/spaCy", "release-v3.8.21", {"website/docs": ""}),
    "skimage": ("scikit-image/scikit-image", "v0.26.0", {"doc/source": "", "doc/examples": "Examples"}),
    "cv2": ("opencv/opencv", "5.1.0", {"doc/py_tutorials": "Python tutorials", "doc/tutorials": "Tutorials",
                                       **{f"modules/{name}/doc": "Modules" for name in
                                          ("core", "dnn", "geometry", "imgproc", "videoio")}},
            ["samples/python", *(f"modules/{name}/include" for name in (
                "calib core dnn features flann geometry highgui imgcodecs imgproc objdetect photo ptcloud stereo "
                "stitching video videoio").split())]),
    "PIL": ("python-pillow/Pillow", "13.0.0", {"docs": ""}),
    "onnx": ("onnx/onnx", "v1.24.0", {"docs": ""}),
    "onnxruntime": ("microsoft/onnxruntime", "gh-pages", {"docs": ""}),
}
LABELS = {"torch_tutorials": "PyTorch Tutorials"}
SUFFIXES = (".rst", ".md", ".mdx", ".ipynb", ".py", ".markdown", ".doctest")
# Release notes, contributor guides, site plumbing and other languages are not part of learning the API.
EXCLUDE = re.compile(
    r"(?:^|/)(?:_[^/]*|index_?template.*|conf|redirects?|README|CHANGELOG|changelog|changes?|releases?|release_?notes?"
    r"|releasenotes|whats_?new|contribut\w*|CONTRIBUTING|governance|code_of_conduct|CODE_OF_CONDUCT|community|gitwash"
    r"|skips|proposals|docsgen/source/_\w+|Changelog(?:-ml)?|TestCoverage(?:-ml)?|security|about/(?:team|citing)|dev"
    r"|development|developer|jep|jvm|jvm-packages|R-package|scaladocs|java|csharp|android_binary_package|scripts"
    r"|template_tutorial|prototype_index|upgrade|deprecated|_old|todo|authors|license|LICENSE|404|requirements|build"
    r"|search|genindex|navigation|\w*generate\w*|cpp_index|internals|pallas|experimental\.pallas.*|js_tutorials"
    r"|unit|developers?_utils|documenting_opencv|migration_guide|.*-Copy\d+|paper_index|modeling_rules)(?:/|\.\w+$)"
    r"|^docs/cpp|^javascript|/java[-_]|_java_|/javascript|java-(?:package|quick)", re.I)
PLACES = {"onnxruntime": r"^build/", "catboost": r"^(?:installation|_includes)/|/(?:java|r|cli)-",
          "numpy": r"^(?:building|release|reference/(?:c-api|distutils|swig|simd))/|^(?:reference/(?:distutils|swig)|user/c-info)\b",
          "pandas": r"^(?:development|whatsnew)/|/includes/", "scipy": r"^building/|^(?:tutorial/examples|reference/_)",
          "sklearn": r"^(?:developers|binder|templates|sphinxext|images|release_highlights)/|_team|^(?:about|governance|make"
                     r"|presentations|related_projects|roadmap|support|testimonials|min_dep|api_reference)\w*\.|^jupyter",
          "matplotlib": r"^(?:devel|sphinxext|project|install)/|^api/(?:prev|next)_api_changes|^users/(?:prev|next)_whats_new",
          "seaborn": r"^(?:_docstrings|tools|sphinxext)/|^citing", "evaluate": r"/app\.py$|^(?:\w+/)*\w+\.py$",
          "cv2": r"^(?:cuda|hal)\.", "sentence_transformers": r"\.py$", "torchaudio": r"^custom_directives"}
# Parts of the documentation that the rules above would leave out
KEEP = {"python": r"^__(?:main|future)__|^_thread", "jax": r"^(?:pallas|jep|internals)/|^\d+/pallas",
        "huggingface_hub": r"^(?:guides/(?:search|community)|package_reference/community)", "PIL": r"^handbook/security",
        "nltk": r"^generate", "sentence_transformers": r"^migration_guide|README", "evaluate": r"README",
        "onnxruntime": r"^execution-providers/plugin-ep-libraries/development", "catboost": r"^installation/python",
        "matplotlib": r"^api/_enums|unit", "optuna": r"^tutorial/README"}


class Index:
    """Look up API names in the bundled references, following re-exports and base classes."""

    def __init__(self, data):
        self.names, self.aliases, self.cache = {}, {}, {}
        self.silent = set()  # Entries without a docstring
        for file in data.glob("*.index.gz"):
            if "_guide." not in file.name:
                for row in json.loads(gzip.decompress(file.read_bytes())):
                    self.names[row[0]] = row[7] if len(row) > 7 else ()
                    if not row[2]:
                        self.silent.add(row[0])
        for file in data.glob("*.alias.gz"):
            self.aliases.update(json.loads(gzip.decompress(file.read_bytes())))
        for name in list(self.names):
            while not name.startswith("Python: ") and "." in name:
                name = name.rpartition(".")[0]
                self.names.setdefault(name, ())

    def find(self, name, depth=0):
        if name in self.names:
            return name
        if depth > 6 or not name:
            return None
        if name in self.cache:
            return self.cache[name]
        found = None
        if name in self.aliases:
            found = self.find(self.aliases[name], depth + 1)
        elif name.startswith("tensorflow.keras"):
            found = self.find(name[len("tensorflow."):], depth + 1)
        else:
            owner, _, leaf = name.rpartition(".")
            owner = owner and self.find(owner, depth + 1)
            if owner:
                for base in (owner, *self.names[owner]):
                    base = base if base in self.names else self.aliases.get(base)
                    if base and (f"{base}.{leaf}" in self.names or f"{base}.{leaf}" in self.aliases):
                        found = self.find(f"{base}.{leaf}", depth + 1)
                        break
        self.cache[name] = found
        return found


class Project:
    def __init__(self, key, checkout, index, lua):
        repository, tag, folders, *_ = PROJECTS[key]
        self.key, self.checkout, self.index, self.lua = key, checkout, index, lua
        self.root = "builtins" if key == "python" else key.partition("_tutorials")[0]
        self.modules = {"torch": ["torch.nn", "torch.nn.functional", "torch.Tensor"], "tensorflow": ["keras"],
                        "torch_tutorials": ["torch.nn", "torch.nn.functional", "torch.utils.data"],
                        "lightning": ["lightning.pytorch", "lightning.pytorch.callbacks"], "jax": ["jax.numpy", "jax.lax"],
                        "flax": ["flax.nnx", "flax.linen"], "spacy": ["spacy.tokens", "spacy.pipeline", "spacy.matcher"],
                        "pandas": ["pandas.DataFrame", "pandas.Series"], "seaborn": ["seaborn.objects"],
                        "matplotlib": ["matplotlib.pyplot", "matplotlib.axes.Axes", "matplotlib.figure.Figure"],
                        "PIL": ["PIL.Image", "PIL.Image.Image"], "statsmodels": ["statsmodels.api"],
                        "keras": ["keras.layers", "tensorflow"], "optuna": ["optuna.samplers", "optuna.trial"]}.get(key, [])
        reference = tag or subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
        self.raw = f"https://raw.githubusercontent.com/{repository}/{reference}/"
        self.web = f"https://github.com/{repository}/blob/{reference}/"
        self.version = re.sub(r"^\D*", "", tag or "")
        self.files, self.titles, self.labels = {}, {}, {}
        for folder, section in folders.items():
            for file in sorted((checkout / folder).rglob("*")):
                source = file.relative_to(checkout).as_posix()
                inside = file.relative_to(checkout / folder).as_posix()
                kept = re.search(KEEP.get(key, "$^"), inside)
                if not file.is_file() or file.suffix not in SUFFIXES or file.stat().st_size > 25_000_000 \
                        or not kept and (EXCLUDE.search(inside) or re.search(PLACES.get(key, "$^"), inside)):
                    continue
                path = posixpath.splitext(inside)[0]
                if key == "keras" and folder == "examples":
                    if "/md/" not in inside:
                        continue
                    path = path.replace("/md/", "/")
                if key != "skimage":
                    path = re.sub(r"(?:_source|_tutorial)(?=/|$)", "", path)
                path = path.removesuffix("/README")
                path = f"{section}/{path}" if section else path.removeprefix("docsgen/source/")
                # The index of a folder is the page of that folder, and the first one is the project's home page.
                if path.endswith("index") and (folder_page := re.sub(r"(?:^|/)index$", "", path)) not in self.files:
                    path = folder_page
                rank = SUFFIXES.index(file.suffix)
                taken = self.files.get(path)
                if taken and posixpath.splitext(taken[0])[0].endswith("/index") and not inside.endswith("index" + file.suffix):
                    self.files[path + "/index"] = self.files.pop(path)  # Both debugging.md and debugging/index.md exist
                if path not in self.files or rank < self.files[path][1]:
                    self.files[path] = (source, rank)
        self.files = {path: source for path, (source, _) in self.files.items()}
        self.made = enumerations(self) if key == "cv2" else {}
        for path, (source, _) in self.made.items():
            self.files[path] = source
        self.sources = {posixpath.splitext(source)[0]: path for path, source in self.files.items()
                        if path not in self.made}
        self.texts = {}
        for path in list(self.files):
            text = self.load(path)
            if text is None or not text.strip() or re.search(r"^:orphan:\s*$\s*\.\. raw", text[:200], re.M):
                self.sources.pop(posixpath.splitext(self.files.pop(path))[0], None)
                continue
            self.texts[path] = text
            self.survey(path, text)

    def find(self, name):
        return self.index.find(name)

    def read(self, source):
        file = self.checkout / source
        try:
            return file.read_text(encoding="utf-8") if file.resolve().is_relative_to(self.checkout.resolve()) else None
        except (OSError, UnicodeDecodeError):
            return None

    def solver(self, name, public):
        """The SciPy website documents the options of each method from the function that implements it."""
        module, _, function = name.rpartition(".")
        tree = ast.parse(self.read(module.replace(".", "/") + ".py") or "")
        found = next((node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == function), None)
        text = inspect.cleandoc(ast.get_docstring(found) or "") if found else ""
        text = re.sub(r"(?<![`:\w])`([^`\n]+)`(?![`_])", r"``\1``", text)
        text = re.sub(r"^-{3,}$", lambda m: "^" * len(m[0]), text, flags=re.M)  # Below the title of the page
        return f"For :func:`{public}`. {text}" if text else ""

    def locate(self, source):
        """Find the page made from a file, given a path with or without its extension."""
        for candidate in (source, posixpath.splitext(source)[0], source + "/index"):
            if candidate in self.sources:
                return self.sources[candidate]
        if self.key == "spacy" and "/" in source:
            return self.sources.get("website/docs/" + source.strip("/")) or self.sources.get(f"website/docs/{source.strip('/')}/index")
        folder = next(iter(PROJECTS[self.key][2]))
        return self.sources.get(f"{folder}/{posixpath.splitext(source)[0]}")

    def load(self, path):
        text = self.made[path][1] if path in self.made else self.read(self.files[path])
        if text is None:
            return None
        text = text.replace("\r\n", "\n").lstrip("\ufeff").replace("{{ header }}\n", "")
        if self.files[path].endswith(".ipynb"):
            try:
                return gm.from_notebook(text, self.key == "seaborn")
            except (ValueError, KeyError):
                return None
        if self.files[path].endswith(".py"):
            return gm.from_gallery(text)
        return text

    def is_rst(self, path):
        return self.files[path].endswith((".rst", ".py", ".doctest")) or self.key == "seaborn"

    def survey(self, path, text):
        """Record the page title and the labels that other pages may link to."""
        lines = text.split("\n")
        front = re.match(r"---\n(.*?)\n---\n", text, re.S)
        title = re.search(r"^title:\s*[\"']?(.+?)[\"']?\s*$", front[1], re.M) if front else None
        title = title[1] if title else None
        pending, fenced = [], False
        for n, line in enumerate(lines):
            if front and n <= front[0].count("\n"):
                continue
            if re.match(r"\s*```", line):
                fenced = not fenced
            if fenced:
                continue
            label = re.match(r"\s*(?:\.\. _`?([^`:\n]+)`?:\s*$|\(([\w.:-]+)\)=\s*$|@anchor\s+(\w+)\s*$)", line)
            if label:
                pending.append((label[1] or label[2] or label[3]).strip())
                continue
            heading = re.match(r"#{1,5}\s+(.+?)\s*$", line) if not self.is_rst(path) else None
            if not heading and n + 1 < len(lines) and line.strip() and not line.startswith((" ", "..", "|", "-")) \
                    and re.fullmatch(r"([=\-~^\"'*+#`.])\1{2,}\s*", lines[n + 1]):
                heading = re.match(r"(.+?)\s*$", line)
            if heading:
                raw = re.sub(r"\s*\{[#:]?[^{}]*\}\s*$", "", heading[1])
                doxygen = re.search(r"\{#([\w-]+)\}", heading[1])
                text_only = plain(raw)
                title = title or text_only
                for name in [*pending, *([doxygen[1]] if doxygen else [])]:
                    self.labels[name.lower()] = (path, text_only)
                pending = []
        for name in pending:
            self.labels.setdefault(name.lower(), (path, title or ""))
        if title and self.key == "catboost":
            title = catboost_variables(title, self)
        self.titles[path] = (title or path.split("/")[-1].replace("_", " ").replace("-", " ").capitalize())[:160]


def plain(text):
    text = re.sub(r" --- ", " \u2014 ", text)
    text = re.sub(r"[:{][\w:]+[:}]`[~!]?([^`<]+?)(?:\s*<[^>]*>)?`", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>|`+|\*\*|[\ue000-\ue009]", "", text)
    text = re.sub(r"(?<![\w*])\*(\w[^*\n]*?)\*(?!\w)", r"\1", text)
    return " ".join(re.sub(r"\\(.)", r"\1", html.unescape(text)).split())


# Formats that only one project uses ----------------------------------------------------------------

def doxygen(text, page):
    project = page.project

    def snippet(match):
        source = project.read("samples/python/" + match[1].partition("samples/python/")[2]) if "python" in match[1] else None
        if source is None:
            return ""
        if match[2]:
            parts = source.split(f"[{match[2].strip()}]")
            source = parts[1].split("\n", 1)[-1].rsplit("\n", 1)[0] if len(parts) > 2 else ""
        return f"\n```python\n{source.strip(chr(10))}\n```\n" if source.strip() else ""
    text = re.sub(r"@add_toggle_(?:cpp|java)\b.*?@end_toggle", "", text, flags=re.S)
    text = re.sub(r"\s*[@\\]cite\s+\w+(?:\s*,\s*[@\\]cite\s+\w+)*", "", text)
    text = re.sub(r"^[ \t]*@anchor[ \t]+\w+[ \t]*$|^@todo\b.*$", "", text, flags=re.M)
    text = re.sub(r"@add_toggle_python|@end_toggle|@tableofcontents|@cond.*|@endcond|@parblock|@endparblock", "", text)
    text = re.sub(r"@code\{?\.?(\w*)\}?", lambda m: "```" + (m[1].replace("py", "python") if m[1] == "py" else m[1]), text)
    text = text.replace("@endcode", "```")
    text = re.sub(r"[@\\](?:include|snippet(?:lineno)?)\s+(\S+)[ \t]*(.*)", snippet, text)
    text = re.sub(r"^[ \t]*-#", "1.", text, flags=re.M)
    text = re.sub(r"[@\\]note\s+", "\n> **Note** ", text)
    text = re.sub(r"@(?:sa|see)\s*", "\nSee also: ", text)
    text = re.sub(r"@(?:youtube)\{([\w-]+)\}", r"[Watch the video](https://www.youtube.com/watch?v=\1)", text)
    text = re.sub(r"[@\\]ref\s+([\w:.]+)(?:\s+\"([^\"]+)\")?",
                  lambda m: page.label(m[1], m[2]) if m[1].lower() in project.labels else
                  page.symbol(m[1].replace("cv::", "cv2.").replace("::", "."), m[2] or m[1].split("::")[-1]), text)
    text = re.sub(r"[@\\]subpage\s+([\w:.]+)", lambda m: page.label(m[1]), text)
    text = re.sub(r"\*\*cv\.(\w+)\(\)\*\*", lambda m: page.symbol("cv2." + m[1], f"cv.{m[1]}()"), text)
    return re.sub(r"@(?:prev_tutorial|next_tutorial)\{[^}]*\}|@(?:b|c|p|e|anchor)\s+|@authors?.*|@date.*", "", text)


def enumerations(project):
    """The OpenCV website lists the constants of each enumeration, which come from the C++ headers."""
    pages, project.constants = {}, {}
    for file in sorted((project.checkout / "modules").rglob("*.hpp")):
        text = file.read_text(encoding="utf-8", errors="replace")
        source = file.relative_to(project.checkout).as_posix()

        def clean(words):
            words = re.sub(r"^[ \t]*(?://!<?|/\*\*<?|\*(?!\*|/))[ \t]?|\*+/", "", words, flags=re.M)
            return re.sub(r"[@\\]brief\s+|[@\\](?:ingroup|addtogroup|anchor) \S+|!\[[^\]]*\]\([^)]*\)", "", words).strip()
        for match in re.finditer(r"^[ \t]*enum\b(?:\s+(?:struct|class))?\s*(\w*)[^{;()]*\{(.*?)\}\s*\w*\s*;", text, re.M | re.S):
            above = text[:match.start()].rstrip()
            lead = above[above.rfind("/**"):] if above.endswith("*/") else "\n".join(
                itertools.takewhile(lambda line: re.match(r"\s*//!", line), above.split("\n")[::-1]))
            if not above.endswith("*/"):
                lead = "\n".join(lead.split("\n")[::-1])
            owner = re.findall(r"^\s*(?:class|struct)\s+(?:CV_\w+\s+)*(\w+)[^;{]*\{", text[:match.start()], re.M)
            rows, before = [], ""
            for line in re.split(r"\n", re.sub(r"/\*\*.*?\*/", lambda m: m[0].replace("\n", "\ue00b"), match[2], flags=re.S)):
                named = re.match(r"\s*((?:/\*\*.*?\*/\s*)?)([A-Z]\w*)\s*(?:=\s*([^,/]+?))?\s*(?:,|$|(?=/))\s*(.*)$", line)
                more = re.match(r"\s*(//!<?.*|/\*\*.*)$", line)
                if named:
                    names = [f"cv2.{named[2]}", *(f"cv2.{part}_{named[2]}" for part in owner[::-1][:3]),
                             *(f"cv2.{re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', part).upper()}_{named[2]}" for part in owner[::-1][:3])]
                    found = next((name for name in names if name in project.index.names), None)
                    rows.append([found, named[2], clean((before + "\n" + named[1] + "\n" + named[4]).replace("\ue00b", "\n"))])
                    before = ""
                elif more and rows and more[1].startswith("//!<"):
                    rows[-1][2] += "\n" + clean(more[1])
                elif more:
                    before += "\n" + more[1]
            rows = [row for row in rows if row[0]]
            if not rows:
                continue
            title = match[1] or f"{rows[0][0].removeprefix('cv2.')} and related constants"
            path, about = "Enumerations/" + re.sub(r"\W+", "-", title), clean(lead)
            listing = "\n".join(f"- [`{name}`] " + " ".join(words.split()) for name, _, words in rows)
            pages.setdefault(path, (source, f"# {title}\n\n{about}\n\n## Values\n\n{listing}\n"))
            for name, _, words in rows:
                project.constants.setdefault(name, (path, title, words, about))
    return pages


def catboost_variables(text, project):
    if not hasattr(project, "presets"):
        presets = yaml.safe_load(project.read("catboost/docs/en/presets.yaml") or "") or {}
        project.presets = {**(presets.get("default") or {}), **(presets.get("external") or {})}

    def variable(match):
        value = project.presets.get(match[1].strip())
        return str(value) if value is not None else re.split("--|__", match[1].strip())[-1].replace("-", " ")
    return re.sub(r"\{\{\s*([^{}]+?)\s*\}\}", variable, text)


def catboost(text, page, depth=0):
    project = page.project

    def include(match):
        source = posixpath.normpath(posixpath.join(posixpath.dirname(page.source), match[1].partition("#")[0]))
        body = project.read(source)
        return catboost(re.sub(r"^#\s+.*\n", "", body), page, depth + 1).strip() if body and depth < 6 else ""

    text = re.sub(r"\{%\s*include\s+(?:notitle\s+)?\[[^\]]*\]\(([^)]+)\)\s*%\}", include, text)
    text = re.sub(r"\{%\s*if audience[^%]*internal[^%]*%\}.*?\{%\s*endif\s*%\}", "", text, flags=re.S)
    text = catboost_variables(text, project)
    text = re.sub(r"\{%\s*cut\s+\"([^\"]*)\"\s*%\}", r"\n**\1**\n", text)
    text = re.sub(r"\{%\s*note\s+(\w+)[^%]*%\}", lambda m: f"\n**{m[1].capitalize().replace('Info', 'Note')}:**\n", text)
    text = re.sub(r"\{%[^%]*%\}", "", text)
    return re.sub(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)(?:\{[^}]*\})?", lambda m: page.image(m[2], m[1]), text)


def quiet(text):
    """Keep the last line of each progress bar, and the start and end of long output."""
    step = re.compile(r"\s*(?:\d+/(?:\d+|Unknown)\b.*|[EWI]0000 .*)?")
    text = re.sub(r"\x1b\[[\d;]*m|[\b\r]", "", text)
    out, waiting = [], ""
    for block in re.split(r"(^```[^\n]*\n.*?^```[ \t]*$\n?)", text, flags=re.S | re.M):
        lines = block.split("\n")[1:]
        if not block.startswith("```\n"):
            if block.strip():
                out.append(waiting + block)
                waiting = ""
            continue
        lines = [line for line in lines[:next(n for n in range(len(lines) - 1, -1, -1) if lines[n].startswith("```"))] if line.strip()]
        kept = [line for n, line in enumerate(lines)
                if not step.fullmatch(line) or n + 1 < len(lines) and not step.fullmatch(lines[n + 1])]
        if not kept:
            waiting = "\n```\n" + lines[-1] + "\n```\n" if lines else waiting
            continue
        if len(kept) > 60:
            kept = kept[:40] + ["…"] + kept[-10:]
        out.append("\n```\n" + "\n".join(kept) + "\n```\n")
        waiting = ""
    return "".join(out) + waiting


def prepare(text, page):
    key = page.project.key
    if key == "keras":
        return quiet(re.sub(r"^\{\{\w+\}\}\s*$", "", text, flags=re.M))
    if key == "cv2":
        return doxygen(text, page)
    if key == "catboost":
        # Rows without the bar in front only count as a table when every row has it.
        text = re.sub(r"^(?:\|.*|-{3,}\|[-|: ]*|\[.*\|)$", lambda m: m[0] if m[0][0] == "|" else "|" + m[0], text, flags=re.M)
        return catboost(text, page)
    if key == "onnxruntime":
        text = re.sub(r"\{%\s*(?:end)?raw\s*%\}", "", text)
        text = re.sub(r"^\s*(?:\{:[^}\n]*\}|\* TOC.*|\{%.*?%\})\s*$", "", text, flags=re.M)
        return re.sub(r"^## Contents\s*$", "", text, flags=re.M)
    return text


def spacy_details(text, page):
    """The spaCy website documents its API in Markdown rather than in docstrings."""
    front = re.match(r"---\n(.*?)\n---\n", text, re.S)
    source = re.search(r"^source:\s*(\S+)", front[1], re.M) if front else None
    module = source[1].rpartition(".")[0].replace("/", ".") if source else ""
    parts = re.split(r"^(#{2,3} .+)$", text[front.end():] if front else text, flags=re.M)

    def named(title):
        name = re.sub(r"\\|\s*\{.*$|<[^>]*>|`", "", title.lstrip("# ")).strip()
        return name, (page.project.find(f"{module}.{name}") or page.reference(name, 3)) if re.fullmatch(r"[\w.]+", name) else None
    title = re.search(r"^title:\s*(\w+)", front[1], re.M) if front else None
    owner = named(title[1])[1] if title else None
    if owner:
        built = next((parts[n + 1] for n in range(1, len(parts) - 1, 2) if "__init__" in parts[n].replace("\\", "")), "")
        page.details[owner] = ("", parts[0].strip() + ("\n\n## Constructor\n" + built if built else ""))
    for n in range(1, len(parts) - 1, 2):
        name, found = named(parts[n])
        if found:
            page.mention(found, 3)
        if found and "__" not in name and len(parts[n + 1].strip()) > 40:
            page.details[found] = ("", parts[n + 1].strip())
        if owner and re.match(r"#+ Attributes\b", parts[n]):
            # Attributes share a table on the page about their class.
            for attribute, about in re.findall(r"^\|\s*`(\w+)`[^|]*\|\s*(.+?)\s*\|\s*$", parts[n + 1], re.M):
                found = page.project.find(f"{owner}.{attribute}")
                if found:
                    page.details.setdefault(found, ("", about.replace("\\|", "|")))


def catboost_symbol(page):
    name = page.path.split("/")[-1].removeprefix("python-reference_").removesuffix("_")
    if not hasattr(page.project, "members"):
        page.project.members = {n.partition(".")[2].lower().replace(".", "_"): n for n in page.project.index.names
                                if n.startswith("catboost.") and not n.startswith(("catboost.core", "catboost.metrics"))}
    return page.project.members.get(name) or page.project.members.get("utils_" + name)


def with_training_parameters(text, project, pandoc):
    """The website describes most constructor arguments of the CatBoost classes on pages of their own."""
    signature = re.match(r"\s*```python\nclass \w+\((.*?)\n```", text, re.S)
    if not signature:
        return text
    if not hasattr(project, "training"):
        project.training = {}
        for path in sorted(project.files):
            if path.startswith("references/training-parameters/"):
                page = gm.Page(project, path, project.files[path])
                made = gm.markdown_blocks(prepare(project.texts[path], page), page, pandoc)
                parts = re.split(r"^## `?-*([\w-]+)[^\n]*$", made, flags=re.M)
                for name, body in zip([part.replace("-", "_") for part in parts[1::2]], parts[2::2]):
                    aliases = re.search(r"^_Alias(?:es)?:?_:?(.*)$", body, re.M)
                    for known in [name, *(re.findall(r"`(\w+)`", aliases[1]) if aliases else [])]:
                        project.training.setdefault(known, (name, body))
    documented = set(re.findall(r"^### (\w+)", text, re.M))
    added = {}
    for name in re.findall(r"^\s*(\w+)=", signature[1], re.M):
        if name not in documented and name in project.training:
            added.setdefault(*project.training[name])
    extra = "".join(f"### {name}\n{re.sub(r'^Command-line:.*$', '', body, flags=re.M)}\n" for name, body in added.items())
    if re.search(r"^## Parameters", text, re.M):
        return re.sub(r"(^## Parameters.*?)(?=^## |\Z)", lambda m: m[1] + "\n" + extra, text, count=1, flags=re.S | re.M)
    return text + "\n\n## Parameters\n" + extra


def convert(project, path):
    page = gm.Page(project, path, project.files[path])
    text = project.texts[path]
    for name, (place, title, words, about) in getattr(project, "constants", {}).items():
        if place == path:
            page.mention(name, 3)
            page.details[name] = ("", f"{doxygen(words, page)}\n\nOne of the values of [{title}](\ue00c{path}).\n\n{doxygen(about, page)}")
    pandoc = pypandoc.get_pandoc_path()
    if project.is_rst(path):
        text = re.sub(r"^:(?:html_theme[\w.]*|notoc|orphan|nosearch|tocdepth|hidetoc|sd_hide_title|no-search):.*\n", "", text, flags=re.M)
        made = gm.from_rst(text, page, pandoc)
    else:
        text = prepare(text, page)
        if project.key == "spacy" and path.startswith("api/"):
            spacy_details(text, page)
        front = re.match(r"\s*---\n(.*?)\n---\n", text, re.S)
        if front:
            teaser = re.search(r"^teaser:\s*(.+)$", front[1], re.M)
            text = (teaser[1].strip("'\"") + "\n\n" if teaser else "") + text[front.end():]
        made = gm.markdown_blocks(text, page, pandoc)
    # The title has its own place on the page.
    made = re.sub(r"\n{3,}", "\n\n", made).strip()
    made = re.sub(r"\A(?:<a [^>]*></a>\s*|\*This model was published[^\n]*\n\s*)*", "", made)
    made = re.sub(r"^# (?!#).*\n+", "", made, count=1, flags=re.M) if re.match(r"(?:.*\n){0,12}?# ", made) else \
        re.sub(r"\A[^\n]+\n(?:=|-){3,}\n+", "", made)
    made = re.sub(r"^## Ind(?:ices|exes) and tables\s*\n(?:\s*[-*] .*\n?)*", "", made, flags=re.M | re.I)
    # Code spans show their text as it is, so a link inside one would appear as HTML.
    made = re.sub(r"(?<!`)`[^`\n]*<a href=[^`\n]*`(?!`)", lambda m: re.sub(r"</?(?:a|code)\b[^>]*>", "", m[0]), made)
    gm.code_mentions(made, page)
    details = {}
    for name, (call, body) in page.details.items():
        body = gm.from_rst(body, page, pandoc) if project.is_rst(path) or project.key not in ("spacy", "cv2") else \
            gm.markdown_blocks(body, page, pandoc)
        body = re.sub(r"\[([^\]]*)\]\(\ue00c([^)]*)\)", rf'<a href="doc:{project.key}:\2">\1</a>', body)
        details[name] = gm.structure(body)
    if project.key == "catboost" and "python-reference" in path:
        found = catboost_symbol(page)
        if found:
            page.mention(found, 4)
            details[found] = gm.structure(with_training_parameters(made, project, pandoc))
    prose = re.sub(r"```.*?```|<[^>]+>|^[#>*|\-].*$", " ", made, flags=re.S | re.M)
    first = next((plain(part) for part in prose.split("\n\n") if len(plain(part)) > 40
                  and not re.match(r"\W*(?:Authors?|Date|Click|Note|View|Created|Last|Copyright|Licensed)\b", plain(part))), "")
    return path, made, first[:210], page.mentions, details, sorted(page.published), page.calls


def split_operators(page):
    """The ONNX operator reference is one page of over a megabyte. Give each operator its own."""
    path, body, *_ = page
    parts = re.split(r"^### (?:<a [^>]*>|</a>|<sub>.*?</sub>|\s)*\*\*(?:<a [^>]*>)*([\w.]+).*$", body, flags=re.M)
    if len(parts) < 20:
        return [page]
    return [(f"{path}/{parts[n]}", parts[n + 1].strip(), plain(parts[n + 1])[:210], {}, {}, [], {})
            for n in range(1, len(parts) - 1, 2)]


def worker(key, checkout, data, lua, share, shares):
    """Convert part of a project in its own process."""
    project = Project(key, Path(checkout), Index(Path(data)), lua)
    out = []
    for path in sorted(project.files)[share::shares]:
        try:
            made = convert(project, path)
            out += split_operators(made) if key == "onnx" and path.startswith("Operators") else [made]
        except Exception as exc:
            print(f"  {key}:{path}: {type(exc).__name__}: {exc}", flush=True)
    return out, project.titles, project.web, project.files


def fetch(key, checkout):
    repository, tag, folders, *more = PROJECTS[key]
    if (checkout / ".git").exists():
        return
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
                    *(["--branch", tag] if tag else []), f"https://github.com/{repository}", str(checkout)],
                   check=True, env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"})
    subprocess.run(["git", "-C", str(checkout), "sparse-checkout", "set", *folders, *(more[0] if more else [])], check=True)


ONNXRUNTIME_API = """
InferenceSession RunOptions SessionOptions ExecutionMode ExecutionOrder GraphOptimizationLevel OrtAllocatorType
OrtArenaCfg OrtMemoryInfo OrtMemType create_and_register_allocator create_and_register_allocator_v2
disable_telemetry_events enable_telemetry_events get_all_providers get_available_providers get_build_info
get_version_string has_collective_ops get_device set_default_logger_callback set_default_logger_severity
set_default_logger_verbosity set_seed OrtValue SparseTensor IOBinding SessionIOBinding OrtDevice ModelMetadata
NodeArg backend.is_compatible backend.prepare backend.run backend.supports_device
"""


def generated_pages(key, checkout):
    """Name the API pages that a website builds with a script of its own rather than with Sphinx."""
    if key in ("tensorflow", "nltk", "skimage", "cv2", "numpy", "pandas", "scipy", "matplotlib", "seaborn"):
        return ["*"]  # Everything that is public
    if key == "einops":
        names = re.findall(r"api/(\w+)\.md", (checkout / "mkdocs.yml").read_text(encoding="utf-8"))
        return ["einops." + part for name in names for part in ([name] if name != "pack_unpack" else ["pack", "unpack"])]
    if key == "onnxruntime":
        # The list is docs/python/api_summary.rst on the main branch, which the website's branch does not hold.
        return ["onnxruntime." + name for name in ONNXRUNTIME_API.split()]
    if key == "sklearn":
        listing = ast.parse((checkout / "doc" / "api_reference.py").read_text(encoding="utf-8"))
        names = []
        for part in ast.walk(listing):
            if isinstance(part, ast.Dict):
                for module, about in zip(part.keys, part.values):
                    if isinstance(module, ast.Constant) and str(module.value).startswith("sklearn") and isinstance(about, ast.Dict):
                        for sections in ast.walk(about):
                            if isinstance(sections, ast.Dict):
                                for title, items in zip(sections.keys, sections.values):
                                    if isinstance(title, ast.Constant) and title.value == "autosummary" and isinstance(items, ast.List):
                                        names += [f"{module.value}.{item.value}" for item in items.elts if isinstance(item, ast.Constant)]
        return names
    if key == "keras":
        return re.findall(r"\"(keras\.[\w.]+)\"", (checkout / "scripts" / "api_master.py").read_text(encoding="utf-8"))
    return ()


def published_names(key, checkout, index):
    """The entries that the website documents, including on pages that the guides leave out."""
    names = {*generated_pages(key, checkout), *documented(key, checkout)}
    return {"*"} if "*" in names else {found for name in names if (found := index.find(name))}


def standard_library_members(names, documented):
    """Match inherited members of the standard library with the class whose text covers them.

    The website describes logging.FileHandler.setLevel, for example, as logging.Handler.setLevel.
    """
    for name in names:
        owner, _, leaf = name.rpartition(".")
        if name in documented or not owner or ":" in name:
            continue
        for cut in range(owner.count("."), 0, -1):
            parts = owner.split(".")
            try:
                value = importlib.import_module(".".join(parts[:cut]))
                value = functools.reduce(getattr, parts[cut:], value)
            except (ImportError, AttributeError):
                continue
            for base in getattr(value, "__mro__", ()) if isinstance(value, type) else ():
                places = [base.__module__, base.__module__.lstrip("_"), base.__module__.rpartition(".")[0]]
                makes = [f"{place}.{kind}.{leaf}" for place in places for kind in (base.__qualname__, base.__qualname__.lstrip("_"))]
                # The functions of the random module are the methods of a hidden Random object.
                found = next((made for made in (*makes, *([f"random.{leaf}"] if base.__name__ == "Random" else [])) if made in documented), None)
                if found:
                    yield name, found
                    break
            break


def complete_standard_library(data, checkout):
    """Give an entry to every name in Python's library reference. The index already has the most common modules."""
    sys.path.insert(0, str(ROOT / "reference" / "scripts"))
    import build_index
    rows = json.loads(gzip.decompress((data / "python.index.gz").read_bytes()))
    known = {row[0] for row in rows}
    names = {name: kind for name, kind in standard_library(checkout).items() if name not in known}
    fresh = build_index.Pack("python", {})
    warnings.simplefilter("ignore")
    modules = {name.rpartition(".")[0] for name, kind in names.items() if kind not in ("method", "attribute")}
    for name in sorted(modules - known):
        try:
            fresh.add(name, name, build_index.doctext(importlib.import_module(name)), kind="module", bare=True)
        except Exception:
            fresh.add(name, name, "", kind="module", bare=True)  # Windows only, or not installed here
    for name, kind in sorted(names.items()):
        try:
            value = build_index.locate(name)
        except Exception:
            value = None
        plain = value is None or kind in ("constant", "attribute") and not inspect.isdatadescriptor(value)
        if plain:
            fresh.add(name, build_index.call_name(name), "", kind=kind, bare=True)
        else:
            fresh.add_obj(name, value, kind, bare=True)
        if name not in fresh.rows:
            fresh.add(name, build_index.call_name(name), "", kind=kind, bare=True)
        if kind == "class" and isinstance(value, type):
            bases = [f"{base.__module__.lstrip('_')}.{base.__qualname__}" for base in value.__mro__[1:] if base is not object]
            bases = [base for base in bases if base in known or base in names]
            if bases:
                fresh.rows[name].append(bases)
    if not fresh.rows:
        return 0
    count = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
    chunk = next(item["chunk"] for item in count["packs"] if item["id"] == "python")
    bodies = []
    for n in range(len(list(data.glob("python.doc.*.gz")))):
        bodies += json.loads(gzip.decompress((data / f"python.doc.{n}.gz").read_bytes()))
    for row in fresh.rows.values():
        row[3] += len(bodies)
    bodies += list(fresh.docs)
    rows = sorted(rows + list(fresh.rows.values()), key=lambda row: row[0].lower())
    (data / "python.index.gz").write_bytes(pack(rows))
    for n in range(0, len(bodies), chunk):
        (data / f"python.doc.{n // chunk}.gz").write_bytes(pack(bodies[n:n + chunk]))
    print(f"Python: {len(fresh.rows)} more entries", flush=True)
    return len(rows)


def seaborn_examples(data, checkout):
    """The seaborn website shows a notebook of examples for each function, which the docstring only names."""
    rows = {row[0]: row for row in json.loads(gzip.decompress((data / "seaborn.index.gz").read_bytes()))}
    chunk = next(item["chunk"] for item in json.loads((data / "catalog.json").read_text(encoding="utf-8"))["packs"] if item["id"] == "seaborn")
    parts = {}
    for file in sorted((checkout / "doc" / "_docstrings").glob("*.ipynb")):
        row = rows.get("seaborn." + file.stem)
        if not row:
            continue
        part = row[3] // chunk
        parts.setdefault(part, json.loads(gzip.decompress((data / f"seaborn.doc.{part}.gz").read_bytes())))
        lines = []
        for cell in json.loads(file.read_text(encoding="utf-8"))["cells"]:
            source = "".join(cell["source"]).strip()
            if source and "hide" not in cell.get("metadata", {}).get("tags", []):
                lines += [">>> " + line if not line.startswith((" ", ")")) else "... " + line for line in source.split("\n") if line.strip()] \
                    if cell["cell_type"] == "code" else [source]
                lines.append("")
        body = parts[part][row[3] % chunk]
        parts[part][row[3] % chunk] = re.sub(r"^\.\. include:: \S*docstrings/\S+$", lambda m: "\n".join(lines).strip(), body, flags=re.M)
    for part, bodies in parts.items():
        (data / f"seaborn.doc.{part}.gz").write_bytes(pack(bodies))


def pack(value):
    raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    return gzip.compress(raw, compresslevel=9, mtime=0)


def same_text(names, published, spots, data, key):
    """Extend what the website says to the other names of the same function, such as optax.huber_loss."""
    rows = json.loads(gzip.decompress((data / f"{key}.index.gz").read_bytes()))
    twins = {}
    for row in rows:
        if row[2] and row[6] in ("function", "class", "callable", "method"):
            twins.setdefault((row[0].rpartition(".")[2], row[3]), []).append(row[0])
    for group in twins.values():
        shown = next((name for name in group if name in spots), None)
        if shown:
            for name in group:
                spots.setdefault(name, spots[shown])
        elif any(name in published or name.rpartition(".")[0] in published for name in group):
            published |= set(group)
    if key == "torchvision":
        # The page of a model also has the weights that it can load.
        models = {name.rpartition(".")[2].lower() for name in published if ".models." in name}
        published |= {name for name in names if name.endswith("_Weights")
                      and name.rpartition(".")[2][:-len("_Weights")].lower() in models}


def write(key, results, data, label, version, also_published=()):
    pages, titles, web, files = [], results[0][1], results[0][2], results[0][3]
    for part in results:
        pages += part[0]
    pages.sort()
    name = key + "_guide"
    for old in data.glob(name + ".*.gz"):
        old.unlink()
    bodies, rows, mentions, details, calls, published = [], [], {}, {}, {}, set(also_published)
    for path, body, summary, mentioned, detailed, shown, called in pages:
        published |= {name for name in shown if name.split(".")[0] == key.partition("_tutorials")[0]}
        words = len(plain(re.sub(r"<a .*?</a>|^#.*$|!?\[[^\]]*\]\([^)]*\)|<img[^>]*>", "", body, flags=re.M)))
        if words < 25 and body.count("<a href=") < 3 or words < 400 and re.search(
                r"(?:has been|was|is) (?:moved|deprecated|removed|deleted)|redirect", body):
            continue
        source = path if path in files else path.rpartition("/")[0]
        rows.append([f"{key}:{path}", titles.get(path, path.split("/")[-1]), summary, len(bodies), "",
                     web + files[source], "guide"])
        # A page that covers a symbol among a hundred others says less about it.
        for symbol, weight in mentioned.items():
            mentions.setdefault(symbol, []).append((weight + 8 / (8 + len(mentioned)), len(bodies)))
        bodies.append(body)
        for symbol, text in detailed.items():
            if len(text) > len(details.get(symbol, "")):
                details[symbol] = text
                calls[symbol] = called.get(symbol, [])
    places = {symbol: [n for _, n in sorted(found, key=lambda item: (-item[0], item[1]))[:6]]
              for symbol, found in sorted(mentions.items())}
    spots = {}
    for symbol, text in sorted(details.items()):
        spots[symbol] = len(bodies)
        bodies.append(text)
    if key == "python":
        names = [row[0] for row in json.loads(gzip.decompress((data / "python.index.gz").read_bytes()))]
        for symbol, source in list(standard_library_members(names, spots)):
            spots[symbol] = spots[source]
            calls[symbol] = calls.get(source, [])
    if "_tutorials" not in key and "*" not in published:
        names = [row[0] for row in json.loads(gzip.decompress((data / f"{key}.index.gz").read_bytes()))]
        same_text(names, published, spots, data, key)
    (data / f"{name}.index.gz").write_bytes(pack(rows))
    (data / f"{name}.links.gz").write_bytes(pack({"mentions": places, "details": spots, "published": sorted(published),
                                                      "calls": {name: found for name, found in sorted(calls.items()) if found}}))
    for n in range(0, len(bodies), CHUNK):
        (data / f"{name}.doc.{n // CHUNK}.gz").write_bytes(pack(bodies[n:n + CHUNK]))
    size = sum(file.stat().st_size for file in data.glob(name + ".*.gz"))
    print(f"{label}: {len(rows)} guides, {len(places)} linked symbols, {len(spots)} detailed, {size // 1024:,} KB", flush=True)
    return dict(id=name, label=label, version=version, count=len(rows), kind="guides", chunk=CHUNK,
                library=key.partition("_tutorials")[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("projects", nargs="*", metavar="project", help=", ".join(PROJECTS))
    parser.add_argument("--checkouts", type=Path, help="keep the Git checkouts here and reuse them")
    args = parser.parse_args()
    keys = args.projects or list(PROJECTS)
    if set(keys) - set(PROJECTS):
        parser.error("Choose from " + ", ".join(PROJECTS))
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        data, checkouts, lua = work / "data", args.checkouts or work / "src", work / "shelf.lua"
        checkouts.mkdir(parents=True, exist_ok=True)
        lua.write_text(gm.LUA, encoding="utf-8")
        with zipfile.ZipFile(ARCHIVE) as archive:
            archive.extractall(data)
        manifest = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
        packs = {item["id"]: item for item in manifest["packs"]}
        for key in keys:
            fetch(key, checkouts / key)
            if key in LABELS:  # The other licenses come with the packages.
                shutil.copy(checkouts / key / "LICENSE", ROOT / "reference" / "licenses" / f"{key}.txt")
        if "python" in keys:
            packs["python"]["count"] = complete_standard_library(data, checkouts / "python") or packs["python"]["count"]
        if "seaborn" in keys:
            seaborn_examples(data, checkouts / "seaborn")
        with ProcessPoolExecutor(4) as pool:
            shares = {key: 4 if key in ("torch", "torch_tutorials", "transformers", "lightning", "scipy", "sklearn", "matplotlib", "statsmodels", "jax",
                                        "torchmetrics", "PIL", "cv2", "skimage", "catboost", "flax", "python") else 1 for key in keys}
            jobs = {key: [pool.submit(worker, key, str(checkouts / key), str(data), str(lua), n, shares[key])
                          for n in range(shares[key])] for key in keys}
            done = {key: [job.result() for job in parts] for key, parts in jobs.items()}
        for key, results in done.items():
            base = packs[key.partition("_tutorials")[0]]
            tag = PROJECTS[key][1]
            label = LABELS.get(key, base["label"])
            packs[key + "_guide"] = write(key, results, data, label, base["version"] if tag and key != "onnxruntime" else "",
                                          published_names(key, checkouts / key, Index(data)))
        manifest["packs"] = list(packs.values())
        (data / "catalog.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        temporary_archive = ARCHIVE.with_suffix(".tmp")
        with zipfile.ZipFile(temporary_archive, "w", zipfile.ZIP_STORED) as archive:
            for file in sorted(data.iterdir()):
                archive.writestr(zipfile.ZipInfo(file.name), file.read_bytes())
        shutil.move(temporary_archive, ARCHIVE)


if __name__ == "__main__":
    main()
