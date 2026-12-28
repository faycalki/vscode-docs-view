"""Export local API help without executing examples. Run with Python 3.10+ and -I."""
import argparse
import ast
import builtins
from concurrent.futures import ThreadPoolExecutor
import copy
import enum
import gzip
import importlib
import importlib.metadata
import importlib.util
import inspect
import json
import os
from pathlib import Path
import pkgutil
import platform
import re
import shutil
import subprocess
import sys
import types
import warnings

# Only import known reference modules. Never walk a user's project or run its code.
MODULES = {
    "python": """builtins argparse array asyncio base64 bisect calendar cmath collections
        collections.abc concurrent.futures contextlib copy csv dataclasses datetime decimal
        enum functools fractions glob gzip hashlib heapq inspect io itertools json logging
        math multiprocessing operator os os.path pathlib pickle pprint queue random re
        shutil sqlite3 statistics string struct subprocess sys tempfile textwrap threading
        time timeit types typing unittest unittest.mock urllib.parse uuid warnings weakref
        xml.etree.ElementTree zipfile zoneinfo""",
    "numpy": """numpy numpy.char numpy.dtypes numpy.emath numpy.exceptions numpy.fft
        numpy.lib.format numpy.lib.recfunctions numpy.lib.stride_tricks numpy.linalg numpy.ma
        numpy.polynomial numpy.polynomial.polynomial numpy.polynomial.chebyshev
        numpy.polynomial.legendre numpy.random numpy.rec numpy.strings numpy.testing
        numpy.typing""",
    "pandas": """pandas pandas.api.types pandas.api.extensions pandas.api.indexers
        pandas.arrays pandas.errors pandas.offsets pandas.plotting pandas.testing
        pandas.tseries.frequencies pandas.tseries.offsets""",
    "sklearn": """sklearn sklearn.base sklearn.calibration sklearn.cluster sklearn.compose
        sklearn.covariance sklearn.cross_decomposition sklearn.datasets sklearn.decomposition
        sklearn.discriminant_analysis sklearn.dummy sklearn.ensemble sklearn.exceptions
        sklearn.feature_extraction sklearn.feature_extraction.image sklearn.feature_extraction.text
        sklearn.feature_selection sklearn.gaussian_process sklearn.gaussian_process.kernels
        sklearn.impute sklearn.inspection sklearn.isotonic sklearn.kernel_approximation
        sklearn.kernel_ridge sklearn.linear_model sklearn.manifold sklearn.metrics
        sklearn.metrics.cluster sklearn.metrics.pairwise sklearn.mixture sklearn.model_selection
        sklearn.multiclass sklearn.multioutput sklearn.naive_bayes sklearn.neighbors
        sklearn.neural_network sklearn.pipeline sklearn.preprocessing sklearn.random_projection
        sklearn.semi_supervised sklearn.svm sklearn.tree sklearn.utils sklearn.utils.class_weight
        sklearn.utils.extmath sklearn.utils.validation""",
    "scipy": """scipy scipy.cluster.hierarchy scipy.cluster.vq scipy.constants scipy.datasets
        scipy.differentiate scipy.fft scipy.fftpack scipy.integrate scipy.interpolate scipy.io
        scipy.io.wavfile scipy.linalg scipy.linalg.blas scipy.linalg.lapack scipy.ndimage
        scipy.odr scipy.optimize scipy.signal scipy.signal.windows scipy.sparse scipy.sparse.csgraph
        scipy.sparse.linalg scipy.spatial scipy.spatial.distance scipy.spatial.transform
        scipy.special scipy.stats scipy.stats.contingency scipy.stats.mstats scipy.stats.qmc""",
    "seaborn": "seaborn seaborn.objects",
    "matplotlib": """matplotlib matplotlib.pyplot matplotlib.axes matplotlib.figure matplotlib.artist
        matplotlib.animation matplotlib.cm matplotlib.colors matplotlib.collections matplotlib.dates
        matplotlib.gridspec matplotlib.image matplotlib.legend matplotlib.lines matplotlib.markers
        matplotlib.patches matplotlib.path matplotlib.projections matplotlib.scale matplotlib.style
        matplotlib.text matplotlib.ticker matplotlib.transforms matplotlib.tri""",
    # A trailing ** also walks the package's other public modules. Names listed first win when the
    # same object is exported from several places.
    "torch": """torch torch.nn torch.nn.functional torch.nn.init torch.nn.utils torch.nn.parallel
        torch.nn.attention torch.optim torch.optim.lr_scheduler torch.optim.swa_utils torch.autograd
        torch.autograd.functional torch.autograd.profiler torch.func torch.fft torch.linalg
        torch.special torch.signal.windows torch.sparse torch.nested torch.masked torch.random
        torch.distributions torch.distributions.constraints torch.distributions.transforms
        torch.utils.data torch.utils.data.distributed torch.utils.checkpoint torch.utils.tensorboard
        torch.utils.cpp_extension torch.utils.dlpack torch.amp torch.accelerator torch.cuda
        torch.cuda.amp torch.cpu torch.mps torch.xpu torch.mtia torch.compiler torch.export torch.fx
        torch.jit torch.onnx torch.profiler torch.hub torch.library torch.overrides torch.package
        torch.futures torch.monitor torch.multiprocessing torch.testing torch.backends
        torch.distributed torch.distributed.fsdp torch.distributed.tensor
        torch.distributed.checkpoint torch.distributed.pipelining torch.distributed.rpc
        torch.distributed.optim torch.distributed.elastic torch.ao.quantization torch.**""",
    "torchvision": """torchvision torchvision.transforms.v2 torchvision.transforms.v2.functional
        torchvision.transforms torchvision.transforms.functional torchvision.models
        torchvision.models.detection torchvision.models.segmentation torchvision.models.video
        torchvision.datasets torchvision.ops torchvision.io torchvision.utils
        torchvision.tv_tensors torchvision.**""",
    "torchaudio": """torchaudio torchaudio.functional torchaudio.transforms torchaudio.models
        torchaudio.pipelines torchaudio.datasets torchaudio.**""",
    "lightning": """lightning lightning.pytorch lightning.pytorch.callbacks lightning.pytorch.loggers
        lightning.pytorch.profilers lightning.pytorch.strategies lightning.pytorch.tuner
        lightning.fabric lightning.pytorch.** lightning.fabric.**""",
    "torchmetrics": "torchmetrics torchmetrics.functional torchmetrics.**",
    "timm": "timm timm.data timm.layers timm.loss timm.optim timm.scheduler timm.utils timm.models timm.**",
    "einops": "einops einops.layers.torch einops.**",
    "transformers": """transformers transformers.modeling_outputs transformers.cache_utils
        transformers.generation transformers.trainer_utils transformers.utils
        transformers.image_transforms transformers.image_utils transformers.audio_utils
        transformers.activations transformers.optimization transformers.pytorch_utils
        transformers.modeling_rope_utils transformers.masking_utils transformers.data
        transformers.utils.logging transformers.utils.quantization_config""",
    "datasets": "datasets datasets.features datasets.**",
    "tokenizers": """tokenizers tokenizers.models tokenizers.normalizers tokenizers.pre_tokenizers
        tokenizers.processors tokenizers.decoders tokenizers.trainers tokenizers.**""",
    "accelerate": "accelerate accelerate.utils accelerate.**",
    "peft": "peft peft.**",
    "diffusers": """diffusers diffusers.schedulers diffusers.image_processor diffusers.loaders
        diffusers.training_utils diffusers.utils diffusers.optimization""",
    "huggingface_hub": "huggingface_hub huggingface_hub.utils huggingface_hub.**",
    "safetensors": "safetensors safetensors.torch safetensors.numpy safetensors.**",
    "evaluate": "evaluate evaluate.**",
    "trl": "trl trl.**",
    "sentence_transformers": """sentence_transformers sentence_transformers.util
        sentence_transformers.losses sentence_transformers.evaluation
        sentence_transformers.cross_encoder sentence_transformers.sparse_encoder
        sentence_transformers.**""",
    "tensorflow": "tensorflow tensorflow.**",
    "keras": """keras keras.layers keras.ops keras.models keras.losses keras.metrics keras.optimizers
        keras.callbacks keras.activations keras.initializers keras.regularizers keras.applications
        keras.**""",
    "jax": """jax jax.numpy jax.numpy.linalg jax.numpy.fft jax.random jax.nn jax.nn.initializers
        jax.lax jax.lax.linalg jax.scipy jax.tree jax.tree_util jax.sharding jax.profiler jax.**""",
    "flax": "flax flax.nnx flax.linen flax.**",
    "optax": "optax optax.losses optax.schedules optax.contrib optax.**",
    "xgboost": "xgboost xgboost.**",
    "lightgbm": "lightgbm lightgbm.**",
    "catboost": "catboost catboost.**",
    "statsmodels": """statsmodels.api statsmodels.formula.api statsmodels.tsa.api
        statsmodels.tsa.stattools statsmodels.stats.api statsmodels.graphics.api statsmodels.**""",
    "imblearn": "imblearn imblearn.over_sampling imblearn.under_sampling imblearn.**",
    "optuna": "optuna optuna.**",
    "shap": "shap shap.explainers shap.plots shap.maskers shap.links shap.**",
    "umap": "umap umap.plot umap.**",
    "nltk": "nltk nltk.tokenize nltk.stem nltk.corpus nltk.tag nltk.chunk nltk.metrics nltk.util nltk.**",
    "spacy": "spacy spacy.tokens spacy.matcher spacy.training spacy.pipeline spacy.displacy spacy.util spacy.**",
    "skimage": "skimage skimage.**",
    "cv2": "cv2 cv2.**",
    "PIL": "PIL PIL.Image PIL.ImageDraw PIL.ImageFont PIL.ImageOps PIL.ImageFilter PIL.ImageEnhance PIL.**",
    "onnx": "onnx onnx.helper onnx.checker onnx.numpy_helper onnx.shape_inference onnx.compose onnx.**",
    "onnxruntime": "onnxruntime onnxruntime.quantization onnxruntime.**",
}
# Modules that the first packs left out. Their classes record what they inherit from, rather than repeat it.
MORE = {
    "numpy": """numpy.ctypeslib numpy.lib numpy.lib.array_utils numpy.lib.introspect numpy.lib.mixins
        numpy.lib.npyio numpy.lib.scimath numpy.polynomial.hermite numpy.polynomial.hermite_e
        numpy.polynomial.laguerre numpy.polynomial.polyutils""",
    "pandas": """pandas.api.interchange pandas.api.typing pandas.io.formats.style pandas.io.json""",
    "sklearn": """sklearn.experimental sklearn.frozen sklearn.utils.arrayfuncs sklearn.utils.discovery
        sklearn.utils.estimator_checks sklearn.utils.graph sklearn.utils.metadata_routing
        sklearn.utils.metaestimators sklearn.utils.multiclass sklearn.utils.optimize
        sklearn.utils.parallel sklearn.utils.random sklearn.utils.sparsefuncs
        sklearn.utils.sparsefuncs_fast""",
    "scipy": """scipy.cluster scipy.io.arff scipy.io.matlab scipy.linalg.interpolative
        scipy.optimize.elementwise scipy.stats.sampling""",
    "matplotlib": """matplotlib.axis matplotlib.backend_bases matplotlib.backend_managers
        matplotlib.backend_tools matplotlib.backends.backend_agg matplotlib.backends.backend_pdf
        matplotlib.backends.backend_pgf matplotlib.backends.backend_ps
        matplotlib.backends.backend_svg matplotlib.backends.registry matplotlib.bezier
        matplotlib.category matplotlib.cbook matplotlib.colorbar matplotlib.colorizer
        matplotlib.container matplotlib.contour matplotlib.dviread matplotlib.font_manager
        matplotlib.ft2font matplotlib.hatch matplotlib.inset matplotlib.layout_engine
        matplotlib.legend_handler matplotlib.mathtext matplotlib.mlab matplotlib.offsetbox
        matplotlib.patheffects matplotlib.projections.geo matplotlib.projections.polar
        matplotlib.quiver matplotlib.rcsetup matplotlib.sankey matplotlib.spines
        matplotlib.table matplotlib.testing matplotlib.testing.compare
        matplotlib.testing.decorators matplotlib.texmanager matplotlib.units matplotlib.widgets
        mpl_toolkits.mplot3d mpl_toolkits.mplot3d.axes3d mpl_toolkits.mplot3d.art3d
        mpl_toolkits.mplot3d.axis3d mpl_toolkits.mplot3d.proj3d mpl_toolkits.axes_grid1
        mpl_toolkits.axes_grid1.anchored_artists mpl_toolkits.axes_grid1.axes_divider
        mpl_toolkits.axes_grid1.axes_grid mpl_toolkits.axes_grid1.axes_rgb
        mpl_toolkits.axes_grid1.axes_size mpl_toolkits.axes_grid1.inset_locator
        mpl_toolkits.axes_grid1.mpl_axes mpl_toolkits.axes_grid1.parasite_axes
        mpl_toolkits.axisartist mpl_toolkits.axisartist.angle_helper
        mpl_toolkits.axisartist.axes_divider mpl_toolkits.axisartist.axis_artist
        mpl_toolkits.axisartist.axisline_style mpl_toolkits.axisartist.axislines
        mpl_toolkits.axisartist.floating_axes mpl_toolkits.axisartist.grid_finder
        mpl_toolkits.axisartist.grid_helper_curvelinear mpl_toolkits.axisartist.parasite_axes""",
}
# Tests, command-line entry points, vendored code and generated internals are not reference material.
EXCLUDE = re.compile(
    r"(?<!^tensorflow)\.tests?(?:\.|$)|\.(?:testing_utils|conftest|commands|cli|scripts|examples?|benchmarks?|dummy\w*|\w+_pb2?|\w+_pb2_grpc"
    r"|sandbox|compat|third_party|_\w+)(?:\.|$)"
    r"|^tensorflow\.(?:keras|python|core|compiler|tsl|xla|include|tools|lite\.(?:python|toco|tools)|\w+\.python)(?:\.|$)"
    r"|^(?:keras\.(?:src|legacy)|nltk\.app|nltk\.book|statsmodels\.datasets|lightning\.(?:app|data))(?:\.|$)"
    r"|^torch\.(?:contrib|include|bin|lib|share|utils\.(?:benchmark\.\w+|bottleneck|model_dump|viz|hipify|data\.datapipes))(?:\.|$)"
    r"|^onnxruntime\.(?:transformers|tools|datasets)(?:\.|$)|^onnx\.(?:reference\.ops|backend\.test)(?:\.|$)"
    r"|^spacy\.lang\.|^jax\.(?:lib|extend\.mlir|experimental\.(?:mosaic|pallas\.ops|source_mapper))(?:\.|$)"
    r"|^torch\.fx\.experimental\.(?:migrate_gradual_types|unification)(?:\.|$)|^torch\.distributed\.flight_recorder"
    r"|^cv2\.(?:typing|utils|gapi|misc|mat_wrapper)(?:\.|$)")
# These expose a public facade over code that lives elsewhere in the package.
FACADES = {"torch", "tensorflow", "keras", "jax", "cv2", "PIL", "catboost", "onnx", "tokenizers"}
# TensorFlow and Keras generate their public modules, and list all of them as attributes.
GENERATED = {"tensorflow", "keras"}
DISTRIBUTION = {"sklearn": "scikit-learn", "imblearn": "imbalanced-learn", "umap": "umap-learn",
                "skimage": "scikit-image", "PIL": "pillow", "sentence_transformers": "sentence-transformers",
                "cv2": ("opencv-python", "opencv-python-headless", "opencv-contrib-python",
                        "opencv-contrib-python-headless")}
LABELS = dict(python="Python", numpy="NumPy", pandas="pandas", sklearn="scikit-learn",
              scipy="SciPy", seaborn="seaborn", matplotlib="Matplotlib", torch="PyTorch",
              torchvision="torchvision", torchaudio="torchaudio", lightning="Lightning",
              torchmetrics="TorchMetrics", timm="timm", einops="einops", transformers="Transformers",
              datasets="Datasets", tokenizers="Tokenizers", accelerate="Accelerate", peft="PEFT",
              diffusers="Diffusers", huggingface_hub="Hugging Face Hub", safetensors="safetensors",
              evaluate="Evaluate", trl="TRL", sentence_transformers="Sentence Transformers",
              tensorflow="TensorFlow", keras="Keras", jax="JAX", flax="Flax", optax="Optax",
              xgboost="XGBoost", lightgbm="LightGBM", catboost="CatBoost", statsmodels="statsmodels",
              imblearn="imbalanced-learn", optuna="Optuna", shap="SHAP", umap="UMAP", nltk="NLTK",
              spacy="spaCy", skimage="scikit-image", cv2="OpenCV", PIL="Pillow", onnx="ONNX",
              onnxruntime="ONNX Runtime")
# The original packs list inherited members under every class. The AI/ML packs record base classes
# instead, because thousands of models inherit the same hundred methods.
FLAT = {"python", "numpy", "pandas", "sklearn", "scipy", "seaborn", "matplotlib"}
DISPATCH = {
    "pandas.DataFrame.": "df.", "pandas.Series.": "s.", "numpy.ndarray.": "arr.",
    "numpy.random.Generator.": "rng.", "matplotlib.axes.Axes.": "ax.",
    "matplotlib.figure.Figure.": "fig.", "sklearn.metrics.ConfusionMatrixDisplay.": "display.",
    "torch.Tensor.": "tensor.",
    "pandas.api.typing.DataFrameGroupBy.": "df.groupby(...).",
    "pandas.api.typing.SeriesGroupBy.": "s.groupby(...).",
    "pandas.api.typing.Rolling.": "df.rolling(...).",
    "pandas.api.typing.Resampler.": "df.resample(...).",
}
PREFIX = {"builtins.": "", "numpy.": "np.", "pandas.": "pd.", "seaborn.": "sns.",
          "matplotlib.pyplot.": "plt.", "scipy.stats.": "stats.", "torch.nn.functional.": "F.",
          "torch.nn.": "nn.", "tensorflow.": "tf.", "jax.numpy.": "jnp.", "xgboost.": "xgb.",
          "lightgbm.": "lgb.", "statsmodels.api.": "sm.", "flax.nnx.": "nnx.", "flax.linen.": "nn."}
INDEXING = {"pandas.DataFrame.loc": "[rows, columns]", "pandas.DataFrame.iloc": "[rows, columns]",
            "pandas.DataFrame.at": "[row, column]", "pandas.DataFrame.iat": "[row, column]",
            "pandas.Series.loc": "[label]", "pandas.Series.iloc": "[position]",
            "pandas.Series.at": "[label]", "pandas.Series.iat": "[position]"}
SKIP = {"test", "tests", "testmod", "testfile", "Tester", "PytestTester", "bench"}
STDLIB_FOREIGN = {"posix", "nt", "posixpath", "ntpath", "genericpath", "_io", "_datetime",
                  "_collections", "_functools", "_operator", "_stat", "_thread", "_sqlite3"}
STARTER = Path(__file__).with_name("cards.json")
# Names that the projects document in places that a walk through their public modules does not reach.
DOCUMENTED = Path(__file__).with_name("documented.json")
CHUNK = 64


def packed(path, value):
    raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
    path.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))


def call_name(name):
    for prefix, alias in {**DISPATCH, **PREFIX}.items():
        if name.startswith(prefix):
            return alias + name[len(prefix):]
    return name


def strip_head(doc):
    lines = doc.splitlines()
    while lines and (not lines[0].strip() or re.match(r"^(?:[\w.]+\(|[=-]{3,}$)", lines[0])):
        lines.pop(0)
    return " ".join(" ".join("\n".join(lines).partition("\n\n")[0].splitlines()).split())[:210]


def header_signatures(doc, leaf, display):
    lines = doc.splitlines()
    found = []
    # Many C methods and NumPy ufuncs only publish their real syntax in the doc header.
    pattern = re.compile(r"^(?:[\w.]+\.)?" + re.escape(leaf) + r"\s*(\(.*)")
    i = 0
    while i < min(7, len(lines)):
        match = pattern.match(lines[i].strip())
        if not match:
            break
        form = match[1]
        while form.count("(") > form.count(")") and i + 1 < min(9, len(lines)):
            i += 1
            form += " " + lines[i].strip()
        if ")" in form:
            found.append(display + form[:form.rfind(")") + 1])
        i += 1
    return "\n".join(found)


def signature(obj, name, doc, method=False):
    display = call_name(name)
    if name in INDEXING:
        return display + INDEXING[name]
    if not callable(obj):
        return display
    header = header_signatures(doc, name.split(".")[-1], display)
    try:
        sig = inspect.signature(obj)
        params = list(sig.parameters.values())
        if (method or any(name.startswith(key) for key in DISPATCH)) and params and params[0].name in {"self", "cls"}:
            params = params[1:]
        bare = sig.replace(parameters=[p.replace(annotation=inspect.Parameter.empty) for p in params],
                           return_annotation=inspect.Signature.empty)
        form = str(bare)
        if header and (form.startswith("(*args") or form.startswith("(*a,") or not params):
            return header
        form = re.sub(r" at 0x[0-9a-fA-F]+", "", form)
        return display + form
    except (TypeError, ValueError, AttributeError, RecursionError):
        return header or ""


def doctext(obj):
    try:
        doc = inspect.getdoc(obj)
    except Exception:
        return ""
    return doc if isinstance(doc, str) else ""


def opencv_doc(doc):
    """Turn OpenCV's Doxygen comments into the sections used by the other packages."""
    out, params, returns = [], [], []
    target = out
    for line in doc.splitlines():
        if not out and re.match(r"\w+\(.*\) -> ", line):
            continue  # The signature has its own place on the page.
        line = re.sub(r"^\.\s?", "", line)
        found = re.match(r"\s*@(param|return|returns)(?:\[\w+\])?\s+(.*)", line)
        if found:
            target = params if found[1] == "param" else returns
            name, _, text = found[2].partition(" ")
            target.append(f"    {name}: {text}" if target is params else "    " + found[2])
        elif target is not out and not line.strip():
            target = out
        else:
            line = re.sub(r"@(?:brief|note|ref|sa|see|b|c|p)\s+", "", line)
            target.append("        " + line.strip() if target is not out else line)
    if params:
        out += ["", "Args:", *params]
    if returns:
        out += ["", "Returns:", *returns]
    return "\n".join(out).strip()


def synopsis(doc):
    first = doc.partition("\n\n")[0]
    if len(first) < 400 and not re.match(r"^[\w.]+\(", first):
        return " ".join(first.split())[:210]
    return strip_head(doc)


def python_files(package):
    """Every source file of an installed package that is part of its reference, with its module name."""
    for folder in [Path(entry) / package for entry in sys.path if (Path(entry) / package).is_dir()][:1]:
        for file in sorted(folder.rglob("*.py")):
            name = ".".join([package, *file.relative_to(folder).with_suffix("").parts]).removesuffix(".__init__")
            if not re.search(r"\.(?:tests?|testing|test_utils|benchmark|examples?|vendor|third_party)(?:\.|$)|\.dummy_", name):
                yield name, file


class Source:
    """Read documentation from source files, for code that cannot be imported here.

    Many integrations need a package that does not install next to the others, such as PySpark or Paddle.
    """

    def __init__(self, packages):
        self.modules, self.owners = {}, {}
        for package in packages:
            for name, file in python_files(package):
                text = file.read_text(encoding="utf-8", errors="replace")
                self.modules[name] = text
                for found in re.findall(r"^[ \t]*(?:class|(?:async[ \t]+)?def)[ \t]+([A-Za-z]\w*)", text, re.M):
                    self.owners.setdefault(found, []).append(name)
        self.trees = {}

    def tree(self, module):
        """The public definitions and imports of a module, including those inside try and if blocks."""
        if module not in self.trees:
            found, imports, exports = {}, {}, None
            try:
                queue = list(ast.parse(self.modules.get(module, "")).body)
            except SyntaxError:
                queue = []
            package = module if any(name.startswith(module + ".") for name in self.modules) else module.rpartition(".")[0]
            while queue:
                node = queue.pop(0)
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if ast.get_docstring(node) or node.name not in found:
                        found[node.name] = node
                elif isinstance(node, ast.ImportFrom):
                    base = package.split(".")
                    base = base[:len(base) - node.level + 1] if node.level else []
                    for alias in node.names:
                        imports[alias.asname or alias.name] = (".".join([*base, *([node.module] if node.module else [])]), alias.name)
                elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                    try:
                        exports = list(ast.literal_eval(node.value))
                    except (ValueError, TypeError):
                        pass
                for field in ("body", "orelse", "handlers"):
                    if isinstance(node, (ast.If, ast.Try, ast.ExceptHandler)):
                        queue += getattr(node, field, [])
            self.trees[module] = found, imports, exports
        return self.trees[module]

    def find(self, module, name, depth=0):
        """The module and syntax tree of a class or function that a module defines or imports."""
        found, imports, _ = self.tree(module)
        if name in found:
            return module, found[name]
        if name in imports and depth < 6:
            return self.find(*imports[name], depth + 1)
        return None

    def anywhere(self, name):
        """The best guess for a name that the package gets from a lazy module."""
        places = [module for module in self.owners.get(name, ()) if name in self.tree(module)[0]]
        places.sort(key=lambda module: (not ast.get_docstring(self.tree(module)[0][name]), module.count("."), module))
        return (places[0], self.tree(places[0])[0][name]) if places else None


def written_signature(node, method=False):
    """The arguments of a function as its source has them, without annotations."""
    args = copy.deepcopy(node.args)
    for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, *filter(None, (args.vararg, args.kwarg))]:
        arg.annotation = None
    static = any(isinstance(item, ast.Name) and item.id == "staticmethod" for item in node.decorator_list)
    if method and not static:
        first = args.posonlyargs or args.args
        if first:
            first.pop(0)
    return f"({ast.unparse(args)})"


class Pack:
    def __init__(self, key, usage):
        self.key = key
        self.usage = usage
        self.rows = {}
        self.docs = {}
        self.missing = []
        self.aliases = {}
        self.seen = {}
        self.folders = set()
        self.classes = []
        self.public = {}  # The name of each object, by its id
        self.unread = []  # Names and modules that exist but cannot be imported here

    def add(self, name, sig, doc, summary=None, tags="", url=None, *, kind="symbol", bare=False):
        doc = (doc or "").strip()
        if not name or name in self.rows or not (doc or bare):
            return
        if name in self.usage:
            doc += "\n\nQuick example\n-------------\n" + self.usage[name]
        # Store repeated inherited method docs once even if hundreds of estimators expose them.
        did = self.docs.setdefault(doc, len(self.docs))
        self.rows[name] = [name, sig, synopsis(doc) if summary is None else summary, did, tags, url, kind]

    def add_obj(self, name, obj, kind=None, bare=False):
        doc = doctext(obj)
        if doc or bare:
            try:
                form = signature(obj, name, doc, kind == "method" and self.key not in FLAT)
            except Exception:
                form = ""
            if self.key == "cv2":
                bare = True  # Many methods come with a signature and no description.
                doc = opencv_doc(doc)
            if kind is None:
                if inspect.isclass(obj):
                    kind = "class"
                elif inspect.isroutine(obj) or type(obj).__name__ == "ufunc":
                    kind = "function"
                elif self.key not in FLAT and callable(obj) and hasattr(obj, "__name__"):
                    kind = "function"  # JAX and others wrap functions in callable objects.
                else:
                    kind = "callable" if callable(obj) else "attribute"
            self.add(name, form, doc, kind=kind, bare=bare)

    def members(self, cls, parent):
        for key in dir(cls):
            if key.startswith("_") or key in SKIP:
                continue
            try:
                raw = inspect.getattr_static(cls, key)
                if isinstance(raw, (classmethod, staticmethod)):
                    raw = getattr(cls, key)
                if inspect.isroutine(raw) or isinstance(raw, property) or inspect.isdatadescriptor(raw):
                    self.add_obj(parent + "." + key, raw, "method" if inspect.isroutine(raw) else "attribute")
            except (AttributeError, TypeError, ValueError, ImportError):
                continue

    def module(self, modname, classes=None):
        try:
            try:
                mod = importlib.import_module(modname)
            except ModuleNotFoundError:
                parent, sep, alias = modname.rpartition(".")
                if not sep:
                    raise
                mod = getattr(importlib.import_module(parent), alias)
        except (ImportError, AttributeError, OSError, RuntimeError) as exc:
            self.missing.append(f"{modname} ({type(exc).__name__})")
            return
        self.add(modname, modname, doctext(mod), kind="module")
        exports = getattr(mod, "__all__", None)
        for key in sorted(exports if exports is not None else vars(mod)):
            if key.startswith("_") or key in SKIP:
                continue
            try:
                obj = getattr(mod, key)
                if isinstance(obj, types.ModuleType):
                    continue
                origin = getattr(obj, "__module__", "") or ""
                if exports is None and self.key != "python":
                    namespace = self.key if modname == "seaborn.objects" or self.key == "torch" else mod.__name__
                    if not (origin == namespace or origin.startswith(namespace + ".")):
                        continue
                if self.key == "python" and exports is None and modname != "builtins":
                    if origin and not (origin.startswith(modname.split(".")[0]) or origin in STDLIB_FOREIGN or origin.startswith("_" + modname.split(".")[0])):
                        continue
                if not (callable(obj) or isinstance(obj, property)):
                    continue
                name = modname + "." + key
                if classes is not None and id(obj) in self.public:
                    self.aliases.setdefault(name, self.public[id(obj)])
                    continue
                self.add_obj(name, obj, bare=classes is not None and inspect.isclass(obj))
                if name in self.rows:
                    self.public.setdefault(id(obj), name)
                    if inspect.isclass(obj) and self.key != "python":
                        self.aliases.setdefault(f"{obj.__module__}.{obj.__qualname__}", self.public[id(obj)])
                if inspect.isclass(obj):
                    if classes is None:
                        self.members(obj, name)
                    elif name in self.rows:
                        classes.append((name, obj))
                elif self.key == "scipy" and modname == "scipy.stats" and hasattr(obj, "rvs") and hasattr(obj, "cdf"):
                    for method, form in re.findall(r"^\s*([a-z]+)(\([^\n]*\))\s*$", doctext(obj), re.M):
                        if hasattr(obj, method):
                            symbol = name + "." + method
                            self.add(symbol, call_name(symbol) + form, doctext(getattr(obj, method)), kind="method")
                elif self.key == "numpy" and type(obj).__name__ == "ufunc":
                    for method in ("reduce", "accumulate", "outer", "reduceat", "at"):
                        self.add_obj(name + "." + method, getattr(obj, method), "method")
            except (TypeError, AttributeError, ValueError, RuntimeError, ImportError, OSError, RecursionError):
                continue

    def walk(self, modname):
        """Index a module and return its public child modules."""
        try:
            if self.key in GENERATED:
                # Importing tensorflow.distribute by name would load its private implementation.
                mod = importlib.import_module(self.key)
                for part in modname.split(".")[1:]:
                    mod = getattr(mod, part)
            else:
                mod = importlib.import_module(modname)
        except Exception as exc:
            mod = sys.modules.get(modname.rpartition(".")[0])
            mod = getattr(mod, modname.rpartition(".")[2], None)
            if not isinstance(mod, types.ModuleType):
                # Optional integrations are expected to be absent from most environments.
                self.missing.append(f"{modname} ({type(exc).__name__})")
                self.unread.append((modname, None))
                return []
        if modname in self.seen:
            return self.seen[modname]
        exports = getattr(mod, "__all__", None)
        if not isinstance(exports, (list, tuple, set)) or not exports:
            exports = None
        listed = modname in MODULES[self.key].split()
        children = set()
        found, extras, corpora, members = [], [], [], []
        # Lazy packages may omit names from __all__, and some list names that they cannot provide.
        names = {key for key in exports or dir(mod) if isinstance(key, str)}
        # Even PyTorch's __all__ leaves out a few public functions, such as torch.unique.
        more = set(dir(mod)) - names if exports and listed else set()
        for key in sorted(names | more):
            if key.startswith("_") or key in SKIP:
                continue
            try:
                obj = getattr(mod, key)
            except Exception:
                self.unread.append((modname, key))
                continue
            if type(obj).__name__ == "DummyObject" and isinstance(obj, type):
                self.unread.append((modname, key))
            if isinstance(obj, types.ModuleType):
                continue
            if type(obj).__name__ == "LazyCorpusLoader":
                corpora.append((modname + "." + key, obj))
                continue
            if type(obj) is int and key.isupper():  # PIL.Image.LANCZOS is the plain value of a member.
                obj = next((kind[key] for kind in vars(mod).values() if isinstance(kind, enum.EnumMeta)
                            and kind.__module__ == modname and key in kind.__members__ and kind[key] == obj), obj)
            if isinstance(obj, enum.Enum):
                members.append((modname + "." + key, obj))
                continue
            origin = getattr(obj, "__module__", "") or ""
            if origin == "builtins" and not hasattr(builtins, key):
                origin = ""  # Extension types often report no module of their own.
            if not isinstance(origin, str) or not callable(obj) or type(obj).__name__ == "DummyObject":
                continue
            if origin.startswith("typing") or isinstance(obj, types.GenericAlias):
                continue
            if exports is None or key in more:
                inside = self.key if listed or self.key in FACADES else modname
                if origin and not (origin == inside or origin.startswith((inside + ".", "_" + inside))):
                    continue
            elif origin.split(".")[0] in sys.stdlib_module_names and not inspect.isbuiltin(obj):
                continue
            if key not in more:
                found.append((modname + "." + key, obj, exports is not None))
            elif doctext(obj):
                extras.append((modname + "." + key, obj, False))
        for key, obj in list(vars(mod).items()):
            try:
                real = getattr(obj, "__name__", "") if isinstance(obj, types.ModuleType) else ""
            except Exception:
                continue  # A lazy module for an optional integration.
            if not key.startswith("_") and isinstance(real, str) and real.split(".")[0] == self.key:
                name = modname + "." + key
                if real == name or self.key in GENERATED and "._" in real:
                    children.add(name)
                elif not real.startswith(name) and real != self.key:
                    self.aliases.setdefault(name, real)
        if self.key not in GENERATED:
            path = getattr(mod, "__path__", None)
            if type(path) is list:
                # A lazy module can claim the folder that it is in, which would never end.
                path = None if tuple(path) in self.folders else path
                self.folders.add(tuple(path or ()))
            for info in pkgutil.iter_modules(path if type(path).__name__ in ("list", "_NamespacePath") else []):
                children.add(modname + "." + info.name)
        children = sorted(name for name in children if not EXCLUDE.search(name))
        self.seen[modname] = children
        self.found.append((modname, doctext(mod), 0 if listed else 2, found))
        if extras:
            self.found.append((modname, "", 1, extras))
        self.corpora += corpora
        self.enumerated += members
        return children

    def package(self, specs):
        """Index a package once per public object, noting where each one is really defined."""
        self.found, self.corpora, self.enumerated = [], [], []
        for spec in specs:
            queue = [spec.removesuffix(".**")]
            while queue:
                modname = queue.pop(0)
                try:
                    children = self.walk(modname)
                except Exception as exc:  # Lazy modules can fail on any attribute access.
                    self.missing.append(f"{modname} ({type(exc).__name__})")
                    continue
                if spec.endswith(".**"):
                    queue += children
        # Shallow modules first, so torch.optim.Adam wins over torch.optim.adam.Adam.
        order = sorted(self.found, key=lambda item: (item[2], item[0].count(".") if item[2] == 2 else 0))
        public, classes = {}, []
        for modname, doc, rank, found in order:
            self.add(modname, modname, doc, kind="module", bare=True)
            for name, obj, exported in found:
                canonical = public.get(id(obj))
                if canonical and not (rank == 0 and not inspect.isclass(obj)):
                    if canonical != name:
                        self.aliases.setdefault(name, canonical)
                    continue
                before = len(self.rows)
                self.add_obj(name, obj, bare=inspect.isclass(obj) or exported)
                if len(self.rows) == before:
                    continue
                public.setdefault(id(obj), name)
                path = f"{getattr(obj, '__module__', '')}.{getattr(obj, '__qualname__', '')}"
                if path != name and path.split(".")[0] in MODULES and "<" not in path:
                    self.aliases.setdefault(path, name)
                if inspect.isclass(obj):
                    classes.append((name, obj))
        self.documented(public, classes)
        self.unreadable()
        for name, corpus in self.corpora:  # Such as nltk.corpus.stopwords, which loads its data on first use
            reader = getattr(corpus, "_LazyCorpusLoader__reader_cls", None)
            if name not in self.rows and inspect.isclass(reader):
                self.add(name, name, doctext(reader), kind="attribute", bare=True)
                self.rows[name].append([public.get(id(reader), f"{reader.__module__}.{reader.__qualname__}")])
        for name, member in self.enumerated:  # Such as PIL.Image.BILINEAR
            owner = public.get(id(type(member)))
            if owner and name not in self.rows:
                self.add(f"{owner}.{member.name}", call_name(f"{owner}.{member.name}"), "", kind="attribute", bare=True)
                self.aliases.setdefault(name, f"{owner}.{member.name}")
        for name, cls in classes:
            if type(cls).__name__ == "tensortype":  # torch.FloatTensor and other legacy names.
                self.rows[name].append(["torch.Tensor"])
            else:
                self.own_members(name, cls, public)
        self.documented(public, classes, late=True)
        # An undocumented module is only worth a page when it leads somewhere.
        parents = {name.rpartition(".")[0] for name, row in self.rows.items() if row[6] != "module"}
        used = {".".join(parts[:i + 1]) for parts in map(lambda n: n.split("."), parents) for i in range(len(parts))}
        docs = list(self.docs)
        for name in [n for n, row in self.rows.items() if row[6] == "module" and n not in used and not docs[row[3]]]:
            del self.rows[name]

    def unreadable(self):
        """Read what could not be imported from the source files."""
        names = json.loads(DOCUMENTED.read_text(encoding="utf-8")).get(self.key, {}) if DOCUMENTED.exists() else {}
        wanted = [(name.rpartition(".")[0], name.rpartition(".")[2]) for name in names.get("objects", ())]
        if not self.unread and all(f"{module}.{name}" in self.rows or f"{module}.{name}" in self.aliases for module, name in wanted):
            return
        source = Source([self.key, *(["optuna_integration"] if self.key == "optuna" else [])])
        made = {}  # Source position: the name on the page

        def show(name, module, node):
            if name in self.rows or name in self.aliases:
                return
            real = f"{module}.{node.name}"
            known = real if real in self.rows else self.aliases.get(real) or made.get(real)
            if known:
                self.aliases.setdefault(name, known)
                return
            doc = ast.get_docstring(node) or ""
            if not isinstance(node, ast.ClassDef):
                self.add(name, call_name(name) + written_signature(node), doc, kind="function", bare=True)
            else:
                inside = {part.name: part for part in node.body if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef))}
                start = inside.get("__init__")
                doc = doc or start and ast.get_docstring(start) or ""
                self.add(name, call_name(name) + (written_signature(start, True) if start else "()"), doc, kind="class", bare=True)
                bases = []
                for base in node.bases:
                    leaf = ast.unparse(base).rpartition(".")[2]
                    place = source.find(module, leaf)
                    path = f"{place[0]}.{place[1].name}" if place else ".".join(source.tree(module)[1].get(leaf, ("", leaf)))
                    path = path if path in self.rows else self.aliases.get(path) or made.get(path)
                    bases += [path] if path else []
                if bases:
                    self.rows[name].append(bases)
                for part in inside.values():
                    if part.name.startswith("_"):
                        continue
                    about = ast.get_docstring(part)
                    marks = {ast.unparse(item).rpartition(".")[2] for item in part.decorator_list}
                    if marks & {"property", "cached_property"}:
                        self.add(f"{name}.{part.name}", call_name(f"{name}.{part.name}"), about, kind="attribute")
                    elif "setter" not in marks:
                        self.add(f"{name}.{part.name}", call_name(f"{name}.{part.name}") + written_signature(part, True), about, kind="method")
            made[real] = name
            self.aliases.setdefault(real, name)
        order = sorted(self.unread, key=lambda item: (item[0].count("."), item[1] is None, item[0], item[1] or ""))
        for module, key in order:
            if key:
                place = source.find(module, key) or source.anywhere(key)
                if place and (ast.get_docstring(place[1]) or isinstance(place[1], ast.ClassDef)):
                    show(f"{module}.{key}", *place)
            elif module in source.modules:
                found, imports, exports = source.tree(module)
                try:
                    about = ast.get_docstring(ast.parse(source.modules[module]))
                except SyntaxError:
                    continue
                self.add(module, module, about, kind="module", bare=True)
                for name in exports or [*found, *(name for name, (origin, _) in imports.items() if origin.startswith(module + "."))]:
                    place = None if name.startswith("_") else source.find(module, name)
                    if place and (exports or ast.get_docstring(place[1])):
                        show(f"{module}.{name}", *place)
        for module, name in wanted:
            if f"{module}.{name}" not in self.rows and f"{module}.{name}" not in self.aliases:
                place = source.find(module, name) or name[:1].isupper() and source.anywhere(name)
                if place:
                    show(f"{module}.{name}", *place)

    def documented(self, public, classes, late=False):
        """Add what the project's website documents and the walk has missed.

        Members of known classes come late, once the classes have listed their own.
        """
        if not DOCUMENTED.exists():
            return
        names = json.loads(DOCUMENTED.read_text(encoding="utf-8")).get(self.key, {})
        for name in [*names.get("objects", ()), *names.get("described", ())]:
            if name in self.rows or name in self.aliases:
                continue
            try:
                obj = locate(name)
            except Exception:
                # The website has its own text for some names that only exist on an instance.
                if name in names.get("described", ()):
                    self.add(name, call_name(name), "", kind="attribute", bare=True)
                continue
            owner, _, leaf = name.rpartition(".")
            try:
                holder = locate(owner)
            except Exception:
                holder = None
            known = f"{public.get(id(holder))}.{leaf}"
            if inspect.isclass(holder) and id(holder) in public and not inspect.isclass(obj):
                if not late:
                    continue
                if known != name:
                    self.aliases[name] = known
                    if known in self.rows:
                        continue
                    name = known
            elif known != name and known in self.rows:
                self.aliases[name] = known
                continue
            plain = isinstance(obj, (bool, int, float, str, bytes, list, tuple, dict, set, types.NoneType))
            if isinstance(obj, types.ModuleType):
                if obj.__name__ in self.rows and obj.__name__ != name:
                    self.aliases[name] = obj.__name__
                else:
                    self.add(name, name, doctext(obj), kind="module", bare=True)
            elif id(obj) in public and not plain:
                self.aliases[name] = public[id(obj)]
            elif plain or not (callable(obj) or doctext(obj) != doctext(type(obj))):
                own = "" if plain else doctext(obj)
                self.add(name, call_name(name), own, kind="attribute", bare=True)
            else:
                self.add_obj(name, obj, "attribute" if inspect.isdatadescriptor(obj) else None, bare=True)
                if name in self.rows and not plain:
                    public[id(obj)] = name
                    path = f"{getattr(obj, '__module__', '')}.{getattr(obj, '__qualname__', '')}"
                    if path != name and path.split(".")[0] in MODULES and "<" not in path:
                        self.aliases.setdefault(path, name)
                    if inspect.isclass(obj):
                        classes.append((name, obj))

    def own_members(self, name, cls, public):
        bases, folded = [], [cls]
        mro = inspect.getmro(cls)[1:]
        inherited = {part for base in mro if id(base) in public for part in inspect.getmro(base)[1:]}
        for base in mro:
            path = f"{base.__module__}.{base.__qualname__}"
            root = path.split(".")[0]
            if base is object or root in ("typing", "abc"):
                continue
            if id(base) in public:
                bases.append(public[id(base)])
            elif base in inherited:
                continue  # Listed under a public base class already.
            elif root == self.key:
                folded.append(base)  # Private helpers such as _ConvNd document public behavior.
            elif root in MODULES or root in sys.stdlib_module_names:
                bases.append(path)
        if bases:
            self.rows[name].append(bases)
        for owner in folded:
            for key, raw in list(vars(owner).items()):
                if key.startswith("_"):
                    continue
                if isinstance(raw, (classmethod, staticmethod)):
                    raw = getattr(cls, key, raw)
                if inspect.isroutine(raw) or callable(raw) and not inspect.isclass(raw) and hasattr(raw, "__name__"):
                    kind = "method"
                elif inspect.isdatadescriptor(raw):
                    kind = "attribute"
                else:
                    continue
                self.add_obj(name + "." + key, raw, kind)

    def write(self, root, version, kind="docstrings"):
        rows = sorted(self.rows.values(), key=lambda a: a[0].lower())
        packed(root / (self.key + ".index.gz"), rows)
        bodies = list(self.docs)
        for i in range(0, len(bodies), CHUNK):
            packed(root / f"{self.key}.doc.{i // CHUNK}.gz", bodies[i:i + CHUNK])
        if self.aliases:
            names = {k: v for k, v in sorted(self.aliases.items()) if k not in self.rows}
            packed(root / (self.key + ".alias.gz"), names)
        return dict(id=self.key, label=LABELS[self.key], version=version, count=len(rows),
                    kind=kind, chunk=CHUNK, aliases=bool(self.aliases), skippedModules=self.missing)


def locate(name):
    """Import a dotted name, whichever of its parts are modules."""
    parts = name.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            value = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for part in parts[cut:]:
            value = getattr(value, part)
        return value
    raise ImportError(name)


def installed_version(key):
    if key == "python":
        return platform.python_version()
    names = DISTRIBUTION.get(key, key)
    for name in (names,) if isinstance(names, str) else names:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    raise importlib.metadata.PackageNotFoundError(key)


def separately(key, out):
    """Index one library in its own process, so that a crash or conflict cannot stop the rest."""
    part = out / ("part-" + key)
    command = [sys.executable, "-I", "-u", __file__, "--out", str(part), "--only", key]
    run = subprocess.run(command, capture_output=True, text=True, errors="replace")
    try:
        manifest = json.loads((part / "catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        reason = (run.stderr.strip().splitlines() or ["no output"])[-1][:200]
        print(f"Skipped {LABELS[key]} ({reason}).", flush=True)
        shutil.rmtree(part, ignore_errors=True)
        return []
    for file in part.glob("*.gz"):
        file.replace(out / file.name)
    shutil.rmtree(part, ignore_errors=True)
    for pack in manifest["packs"]:
        print(f"{pack['label']} {pack['version']}: {pack['count']:,} entries.", flush=True)
    return manifest["packs"]


def pandas_extras(pack):
    # Accessor classes expose their methods without the need for data or user code.
    import pandas as pd
    accessors = [("pandas.Series.str", pd.Series, "str"), ("pandas.Series.dt", pd.Series, "dt"),
                 ("pandas.Series.cat", pd.Series, "cat"), ("pandas.DataFrame.plot", pd.DataFrame, "plot"),
                 ("pandas.Series.plot", pd.Series, "plot")]
    for name, cls, attr in accessors:
        try:
            api = getattr(cls, attr)
            if inspect.isclass(api):
                pack.add_obj(name, api, "accessor")
                pack.members(api, name)
        except (AttributeError, ImportError, TypeError):
            pass
    for mod, key, public in [
        ("pandas.core.groupby.generic", "DataFrameGroupBy", "pandas.api.typing.DataFrameGroupBy"),
        ("pandas.core.groupby.generic", "SeriesGroupBy", "pandas.api.typing.SeriesGroupBy"),
        ("pandas.core.window.rolling", "Rolling", "pandas.api.typing.Rolling"),
        ("pandas.core.resample", "Resampler", "pandas.api.typing.Resampler"),
    ]:
        try:
            obj = getattr(importlib.import_module(mod), key)
            api_typing = getattr(pd.api, "typing", None)
            actual = public if getattr(api_typing, key, None) is obj else obj.__module__ + "." + key
            pack.members(obj, actual)
        except (ImportError, AttributeError):
            pass


def language(pack, cards):
    try:
        from pydoc_data.topics import topics
    except ImportError:
        topics = {}
    used = set()
    for title, form, blurb, example, topic, tags in cards["python"]:
        key = "Python: " + title
        used.add(topic)
        body = blurb + "\n\nExamples\n--------\n" + example
        if topic and topic in topics:
            body += "\n\nLanguage reference\n------------------\n" + topics[topic]
        pack.add(key, form, body, blurb, tags, kind="syntax")
    for topic, body in topics.items():
        if topic in used:
            continue
        name = body.splitlines()[0].strip()
        pack.add("Python: " + name, "", body, name, topic.replace("-", " "), kind="syntax")


def index(key, out, cards):
    pack = Pack(key, cards["usage"])
    version = installed_version(key)
    if key == "python":
        language(pack, cards)
    else:
        importlib.import_module(key)
    if key in FLAT:
        if key == "sklearn":  # These imports add experimental estimators to the public modules.
            importlib.import_module("sklearn.experimental.enable_iterative_imputer")
            importlib.import_module("sklearn.experimental.enable_halving_search_cv")
        for module in MODULES[key].split():
            pack.module(module)
        if key == "pandas":
            pandas_extras(pack)
        classes = []
        for module in MORE.get(key, "").split():
            pack.module(module, classes)
        pack.documented(dict(pack.public), classes)
        pack.public.update({id(cls): name for name, cls in classes})
        for name, cls in classes:
            pack.own_members(name, cls, pack.public)
        pack.documented(pack.public, classes, late=True)
    else:
        pack.package(MODULES[key].split())
    for name, (form, blurb, example, tags) in cards["constants"].items():
        lib, attr = name.split(".")
        if lib == key and hasattr(importlib.import_module(lib), attr):
            pack.add(name, form, blurb + "\n\nExamples\n--------\n" + example, blurb, tags, kind="constant")
    if key == "cv2":
        import cv2
        for name, value in sorted(vars(cv2).items()):
            if isinstance(value, int) and not isinstance(value, bool) and re.fullmatch(r"[A-Z]\w+", name):
                pack.add("cv2." + name, f"cv2.{name} = {value}", "", kind="constant", bare=True)
    if key == "scipy":  # The page of the module explains its constants in tables.
        import scipy.constants as constants
        for name, about in re.findall(r"^``(\w+)`` {2,}(\S.*)$", inspect.getdoc(constants), re.M):
            value = getattr(constants, name, None)
            if isinstance(value, (int, float)):
                quantity, _, units = about.partition("   ")
                about = f"{quantity.strip()[:1].upper()}{quantity.strip()[1:]}" + (f", in {units.strip()}" if units.strip() else "") + "."
                pack.add(f"scipy.constants.{name}", f"scipy.constants.{name} = {value!r}", about, kind="constant", bare=True)
    if key == "tensorflow":
        import tensorflow
        source = Path(importlib.util.find_spec("tensorflow.python.framework.dtypes").origin).read_text(encoding="utf-8")
        about = dict(re.findall(r"obj=(\w+),\s*doc=\"([^\"]+)\"", source))
        for name in dir(tensorflow):
            if isinstance(getattr(tensorflow, name), tensorflow.DType):
                pack.add("tensorflow." + name, "tf." + name, about.get(name, f"The type {getattr(tensorflow, name).name}."), kind="constant")
                pack.aliases["tensorflow.dtypes." + name] = "tensorflow." + name
    if key == "torch":
        # Hand-written examples are easier to scan than the reference text for the core API.
        for name, form, blurb, example in cards["torch"]:
            row = pack.rows.get(name)
            if row and name not in cards["usage"]:
                body = list(pack.docs)[row[3]] + "\n\nQuick example\n-------------\n" + example
                row[3] = pack.docs.setdefault(body, len(pack.docs))
    for name, tags in cards["keywords"].items():
        if name in pack.rows:
            pack.rows[name][4] = tags
    return pack.write(out, version) if pack.rows else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="+", choices=tuple(MODULES))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    warnings.simplefilter("ignore")
    for name, value in dict(MPLBACKEND="Agg", TF_CPP_MIN_LOG_LEVEL="3", CUDA_VISIBLE_DEVICES="-1",
                            JAX_PLATFORMS="cpu", HF_HUB_OFFLINE="1", TQDM_DISABLE="1",
                            TOKENIZERS_PARALLELISM="false").items():
        os.environ.setdefault(name, value)
    keys = args.only or list(MODULES)
    present = [key for key in keys if key == "python" or importlib.util.find_spec(key)]
    manifest = {"schema": 1, "packs": [], "unavailable": [key for key in keys if key not in present]}
    if len(keys) == 1:
        cards = json.loads(STARTER.read_text(encoding="utf-8"))
        for key in present:
            pack = index(key, args.out, cards)
            if pack:
                manifest["packs"].append(pack)
    else:
        with ThreadPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
            for packs in pool.map(lambda key: separately(key, args.out), present):
                manifest["packs"] += packs
    if not manifest["packs"]:
        raise SystemExit("Could not index any reference modules.")
    (args.out / "catalog.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
