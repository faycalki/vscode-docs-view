"""Rebuild the bundled AI/ML reference packs from pinned PyPI releases.

Needs uv on the path and about 12 GB of temporary disk space. Packs that are not rebuilt keep
their current contents, so one group can be refreshed at a time:

    python3 scripts/refresh_reference.py pytorch jax
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "reference" / "bundled.zip"
LICENSES = ROOT / "reference" / "licenses"
PYTHON = "3.12"
# TensorFlow, JAX and PyTorch often disagree about shared dependencies, so each gets an environment.
GROUPS = {
    "pytorch": {
        "torch": "torch==2.16.0", "torchvision": "torchvision==0.29.2", "torchaudio": "torchaudio==2.11.1",
        "lightning": "lightning==2.6.6", "torchmetrics": "torchmetrics==1.9.0", "timm": "timm==1.0.32",
        "einops": "einops==0.8.2", "transformers": "transformers==5.27.1", "datasets": "datasets==5.2.0",
        "tokenizers": "tokenizers==0.23.3", "accelerate": "accelerate==1.16.0", "peft": "peft==0.22.0",
        "diffusers": "diffusers==0.43.0", "huggingface_hub": "huggingface-hub==2.8.0",
        "safetensors": "safetensors==0.8.0", "evaluate": "evaluate==0.4.6", "trl": "trl==1.20.0",
        "sentence_transformers": "sentence-transformers==6.3.0",
    },
    "tensorflow": {"tensorflow": "tensorflow==2.22.1", "keras": "keras==3.16.0"},
    "jax": {"jax": "jax==0.12.1", "flax": "flax==0.12.12", "optax": "optax==0.2.9"},
    "science": {
        "numpy": "numpy==2.3.5", "pandas": "pandas==2.2.3", "sklearn": "scikit-learn==1.8.0", "scipy": "scipy==1.17.0",
        "seaborn": "seaborn==0.13.2", "matplotlib": "matplotlib==3.10.8",
    },
    "classical": {
        "xgboost": "xgboost==3.5.0", "lightgbm": "lightgbm==4.7.0", "catboost": "catboost==1.2.10",
        "statsmodels": "statsmodels==0.15.0", "imblearn": "imbalanced-learn==0.14.2",
        "optuna": "optuna==5.1.0", "shap": "shap==0.54.1", "umap": "umap-learn==0.6.1", "nltk": "nltk==3.10.4",
        "spacy": "spacy==3.8.21", "skimage": "scikit-image==0.26.0", "cv2": "opencv-python-headless==5.1.0.95",
        "PIL": "pillow==13.0.0", "onnx": "onnx==1.24.0", "onnxruntime": "onnxruntime==1.32.0",
    },
}
# Imported by documented modules, without being documented themselves.
EXTRAS = {"pytorch": ["sentencepiece", "tensorboard", "onnxscript", "jsonargparse[signatures]"],
          "science": ["jinja2"], "classical": ["dask[dataframe]", "distributed", "optuna-integration"]}
COLLECT = """
import importlib.metadata as m, json, re, sys
found = {}
for name in sys.argv[1:]:
    files = [f for f in m.files(name) or [] if re.fullmatch(r"(?:LICEN[CS]E|NOTICE|COPYING).*", f.name, re.I)
             and (".dist-info" in str(f) or len(f.parts) == 2) and f.suffix != ".py"]
    files.sort(key=lambda f: (".dist-info" not in str(f), len(f.parts), str(f)))
    meta = m.metadata(name)
    found[name] = {"text": "\\n\\n".join(f.locate().read_text(encoding="utf-8", errors="replace") for f in files[:3]),
                   "license": " ".join([meta.get("License-Expression") or "", meta.get("License") or "",
                                        *(c for c in meta.get_all("Classifier") or [] if "License" in c)])}
print(json.dumps(found))
"""


def build(group, work):
    env, out = work / (group + "-env"), work / group
    python = env / "bin" / "python"
    subprocess.run(["uv", "venv", "-q", "-p", PYTHON, str(env)], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "-p", str(python), *GROUPS[group].values(),
                    *EXTRAS.get(group, [])], check=True)
    subprocess.run([str(python), "-I", str(ROOT / "reference/scripts/build_index.py"),
                    "--out", str(out), "--only", *GROUPS[group]], check=True)
    manifest = json.loads((out / "catalog.json").read_text(encoding="utf-8"))
    absent = set(GROUPS[group]) - {pack["id"] for pack in manifest["packs"]}
    if absent:
        raise SystemExit("No reference was built for " + ", ".join(sorted(absent)))
    names = {key: spec.split("==")[0] for key, spec in GROUPS[group].items()}
    collected = json.loads(subprocess.check_output([str(python), "-I", "-c", COLLECT, *names.values()]))
    for name in names.values():
        text = collected[name]["text"].strip()
        if not text and "Apache" in collected[name]["license"]:
            text = f"{name} is distributed under the Apache License 2.0. The full text is in Apache-2.0.txt."
        if not text:
            raise SystemExit(f"No license text was found for {name}")
        text = re.sub(r"[ \t]+$", "", text.replace("\r\n", "\n"), flags=re.M)
        (LICENSES / (name + ".txt")).write_text(text + "\n", encoding="utf-8")
    return manifest["packs"], out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("groups", nargs="*", metavar="group", help=", ".join(GROUPS))
    groups = parser.parse_args().groups or list(GROUPS)
    if set(groups) - set(GROUPS):
        parser.error("Choose from " + ", ".join(GROUPS))
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        data = work / "data"
        with zipfile.ZipFile(ARCHIVE) as archive:
            archive.extractall(data)
        manifest = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
        packs = {pack["id"]: pack for pack in manifest["packs"]}
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda group: build(group, work), groups))
        for built, out in results:
            for pack in built:
                for old in data.glob(pack["id"] + ".*.gz"):
                    old.unlink()
                packs[pack["id"]] = pack
            for file in out.glob("*.gz"):
                shutil.copy(file, data / file.name)
        manifest = {"schema": 1, "packs": list(packs.values()), "unavailable": []}
        (data / "catalog.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        temporary_archive = ARCHIVE.with_suffix(".tmp")
        with zipfile.ZipFile(temporary_archive, "w", zipfile.ZIP_STORED) as archive:
            for file in sorted(data.iterdir()):
                # A fixed timestamp keeps the archive identical when the documentation is.
                archive.writestr(zipfile.ZipInfo(file.name), file.read_bytes())
        temporary_archive.replace(ARCHIVE)
    print(f"{ARCHIVE.relative_to(ROOT)}: {sum(pack['count'] for pack in packs.values()):,} entries "
          f"in {len(packs)} packs.")


if __name__ == "__main__":
    main()
