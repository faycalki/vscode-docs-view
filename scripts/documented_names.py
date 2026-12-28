"""List the names that each project's website documents but a walk through the package does not find.

Private modules, objects without a docstring and re-exports from other libraries are easy to miss.
build_index.py adds the names in reference/scripts/documented.json. Run this after a version changes,
with the Git checkouts that refresh_guides.py leaves behind, and before refresh_reference.py:

    python3 scripts/documented_names.py /path/to/checkouts
"""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reference" / "scripts" / "documented.json"
DIRECTIVE = re.compile(r"\s*(?:\.\. |[`:]{3,}\{)([\w:-]+?)(?:::|\})\s*(.*)$")
# Written by hand on the website, so that a name without a docstring still has text.
DESCRIBED = {"function", "method", "class", "attribute", "data", "property", "classmethod", "staticmethod", "exception"}
SKIP = re.compile(r"\._|^torch\.(?:fx\.experimental\.(?:migrate_gradual_types|unification)|utils\.hipify|ao\.ns|onnx\.ops)\b"
                  r"|^jax\.extend\.mlir|^numpy\.(?:distutils|f2py)|^matplotlib\.(?:sphinxext|testing\.conftest)|\.cython_\w+$|\.test$")


def declarations(text, root):
    """Every name that the directives of a reStructuredText or Markdown page document, with the kind of directive."""
    module = ""
    lines = text.replace("\r\n", "\n").split("\n")

    def full(name):
        name = name.strip().lstrip("~!.")
        if name.startswith((root + ".", "mpl_toolkits.")) or name == root:
            return name
        return f"{module or root}.{name}"

    for n, line in enumerate(lines):
        hugging_face = re.match(r"\s*\[\[autodoc\]\]\s*([\w.]+)", line)
        if hugging_face:
            yield full(hugging_face[1]), "autodoc"
        match = DIRECTIVE.match(line)
        if not match:
            continue
        if match[1].startswith(("c:", "cpp:", "js:")):
            continue
        kind, argument = match[1].split(":")[-1], match[2].strip()
        if kind in ("currentmodule", "module", "automodule"):
            module = argument.split()[0] if argument else module
            module = module if module.split(".")[0] in (root, "mpl_toolkits") else f"{root}.{module}" if module else ""
            if kind == "automodule":
                yield module, kind
        elif kind == "autosummary":
            margin = len(line) - len(line.lstrip())
            for entry in lines[n + 1:]:
                if entry.strip() and (len(entry) - len(entry.lstrip()) <= margin and not line.lstrip().startswith("`")
                                      or re.match(r"\s*(?:\.\. |```|:::)", entry)):
                    break
                if re.fullmatch(r"~?[\w.]+", entry.strip()):
                    yield full(entry), kind
        elif (kind.startswith("auto") or kind in DESCRIBED) and argument:
            yield full(argument.split("(")[0].split()[-1 if kind in DESCRIBED else 0]), kind


def standard_library(checkout):
    """Names and kinds of everything that Python's library reference documents, with the classes around them."""
    found, owners = {}, set()
    for file in sorted((checkout / "Doc" / "library").glob("*.rst")):
        module, classes = "builtins", []
        lines = file.read_text(encoding="utf-8").split("\n")
        for n, line in enumerate(lines):
            match = re.match(r"(\s*)\.\. (module|currentmodule|class|exception|function|coroutinefunction|decorator|method"
                             r"|coroutinemethod|classmethod|staticmethod|abstractmethod|attribute|property|data):: *(.*)", line)
            if not match:
                continue
            margin, kind = len(match[1]), match[2]
            while classes and classes[-1][0] >= margin:
                classes.pop()
            if kind in ("module", "currentmodule"):
                module = match[3].strip() or "builtins"
                continue
            calls = [match[3]]  # Some directives describe several calls, one on each line.
            for following in lines[n + 1:]:
                if not re.match(r"\s+[A-Za-z_][\w.]*(?:\(|$)", following) or len(following) - len(following.lstrip()) <= margin + 3:
                    break
                calls.append(following.strip())
            around = classes[-1][1] if classes else ""
            for call in calls:
                name = re.match(r"(?:async |await )?([\w.]*)", call.strip())[1]
                if not name or re.search(r"(?:^|\.)_", name) or f"{module}.{name}".startswith(("test.", "builtins.test.")):
                    continue
                if kind in ("class", "exception"):
                    full = name if name.startswith(module + ".") else f"{around or module}.{name}"
                    if call == calls[0]:
                        classes.append((margin, full))
                    owners.add(full)
                    found[full] = "class"
                elif kind in ("function", "coroutinefunction", "decorator", "data"):
                    full = name if name.startswith(module + ".") else f"{module}.{name}"
                    found.setdefault(full, "constant" if kind == "data" else "function")
                else:
                    owner = around
                    # The class socket.socket shares its name with its module.
                    if f"{module}.{name.split('.')[0]}" not in owners:
                        name = name.removeprefix(module + ".")
                    if name.startswith("loop.") and module == "asyncio":
                        full = "asyncio.AbstractEventLoop" + name[4:]
                        owners.add("asyncio.AbstractEventLoop")
                    elif "." in name and (not owner or name.split(".")[0] == owner.rpartition(".")[2]):
                        full = f"{module}.{name}"
                    else:
                        full = f"{owner or module}.{name}"
                    found.setdefault(full, "attribute" if kind in ("attribute", "property") else "method")
    # Text such as hash.update describes objects whose class has no public name.
    return {name: kind for name, kind in found.items()
            if kind not in ("method", "attribute") or name.rpartition(".")[0] in owners}


def documented(key, checkout):
    """Names and directives of a whole project, including the pages that are left out of the guides."""
    import refresh_guides as guides
    if key in ("python", "torch_tutorials", "spacy", "catboost", "tensorflow", "nltk", "skimage", "cv2"):
        return {}
    found = {name: "autodoc" for name in guides.generated_pages(key, checkout)}
    for folder in guides.PROJECTS[key][2]:
        for file in sorted((checkout / folder).rglob("*")):
            if file.suffix not in (".rst", ".md", ".mdx") or "_templates" in file.parts or not file.is_file():
                continue
            for name, kind in declarations(file.read_text(encoding="utf-8", errors="replace"), key):
                # A page can name a module and still write out the full path of what is in it.
                name = name[name.rfind(f".{key}.") + 1:] if f".{key}." in name else name
                if re.fullmatch(r"\w+(?:\.\w+)*", name) and found.get(name) not in DESCRIBED:
                    found[name] = kind
    return found


def main():
    import refresh_guides as guides
    checkouts = Path(sys.argv[1])
    index = guides.Index(ROOT / "reference" / "data")
    known = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out = {}
    for key in guides.PROJECTS:
        before = known.get(key, {})
        names = {name: kind for name, kind in documented(key, checkouts / key).items() if not SKIP.search(name)}
        lost = [name for name in names if not index.find(name)]
        # Names from an earlier run are in the index because of this list.
        listed = sorted({*lost, *(name for part in before.values() for name in part if name in names)})
        if listed:
            out[key] = {"objects": [name for name in listed if names[name] not in DESCRIBED],
                        "described": [name for name in listed if names[name] in DESCRIBED]}
            print(key, len(out[key]["objects"]), len(out[key]["described"]))
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
