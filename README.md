# Python Syntax Shelf

Click a Python function and read its signature, parameters, and examples in the **Documentation** view. For example, click `where` in `np.where(mask, a, b)`. This fork of Matt Bierner’s Docs View bundles library references so that the panel can answer even when a Python language server returns an empty hover.

## Install

Install **Python Syntax Shelf** by `faycalki` from Extensions, or run `code --install-extension faycalki.python-syntax-shelf`. For a manual install, extract the release kit and choose the enclosed VSIX with **Extensions: Install from VSIX…**. [Marketplace listing](https://marketplace.visualstudio.com/items?itemName=faycalki.python-syntax-shelf)

If you installed the earlier fork as `faycalki.docs-view` or `faycalki.docs-view-enhanced`, disable or uninstall that copy when switching. VS Code treats the new ID as a separate extension. Update any Obsidian search links to use the new ID.

**Documentation** opens automatically in files and notebooks. Drag it to the secondary sidebar or bottom panel if you prefer more width.

## While coding

| Action | Result |
| --- | --- |
| In **Cursor**, click a name or move the caret onto it | The heading shows the symbol kind, its owner, and the selected member. For `frame.groupby`, click **DataFrame** to read the class. The usual editor hover is available below. Blank lines, comments without documentation, and notebook cells without a result keep the last page visible. |
| Click any part of the dotted name under the heading | On `torch.nn.functional.relu`, click **functional**, **nn** or **torch** to open that module. Module pages list their submodules, classes and functions, and class pages list their methods and base classes. Every name is a link. |
| Use **←**, **→** and **↑**, or **Alt+Left**, **Alt+Right** and **Alt+Up** while the view has focus | Go back, forward, or up one level. **Cursor** and **Search** each keep their own history of 50 pages and your place on each page. |
| Click a keyword argument in your code | In `coefplot.plot(xticks_rotation="vertical")`, clicking `xticks_rotation` opens its parameter description. You can also click a documented parameter in the signature or jump directly to **Returns** or **Examples**. |
| Press **Ctrl+Alt+J** (**Cmd+Alt+J** on macOS) or click the magnifier | Search across libraries. Try `np.where`, `df.groupby`, `train_test_split`, `xticks_rotation`, or `list comprehension`. Use ↑/↓ to select, Tab to complete a name, and Enter to open the result in **Search**. It stays there while you edit or change notebook cells. Select **Cursor** to resume following the editor, **Search** to revisit the result, or **New search…** to look up another symbol. |
| Click the pin in the view title | Hold the current **Cursor** page while moving around the editor. Unpin to resume. |
| Run **Python Syntax Shelf: Index Python Environment** | In a trusted workspace, choose a Python 3.10+ executable, including a conda or virtualenv interpreter. Its installed versions replace the corresponding bundled references for this workspace. |
| Run **Python Syntax Shelf: Use Bundled Python Reference** | Return to the shipped snapshot. |

```python
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

values = np.where(mask, a, b)  # Click where
frame = pd.read_csv("data.csv")
frame.groupby("label")        # Click groupby
model = LinearRegression()
model.fit(X, y)               # Click fit
```

## What is included

The bundled catalog has 103,149 API entries from 45 libraries, and 5,320 pages of official guides, tutorials and hand-written API pages for Python and the AI/ML ones.

| Area | Libraries |
| --- | --- |
| Python and data | Python 3.12, NumPy, pandas, SciPy, Matplotlib, seaborn, statsmodels |
| PyTorch | PyTorch, torchvision, torchaudio, Lightning, TorchMetrics, timm, einops |
| Hugging Face | Transformers, Datasets, Tokenizers, Accelerate, PEFT, Diffusers, TRL, Evaluate, Sentence Transformers, Hugging Face Hub, safetensors |
| TensorFlow and JAX | TensorFlow, Keras, JAX, Flax, Optax |
| Classical ML | scikit-learn, XGBoost, LightGBM, CatBoost, imbalanced-learn, Optuna, SHAP, UMAP |
| Language and vision | NLTK, spaCy, OpenCV, scikit-image, Pillow |
| Deployment | ONNX, ONNX Runtime |

Guides come from each project's own documentation source at the bundled version. Open them in three ways:

- Search by title or topic, such as `autograd mechanics` or `fine-tune bert`.
- On a function or class, read **Guides and tutorials** for the pages that explain or use it.
- On a library such as `torch`, open **PyTorch documentation** or **PyTorch Tutorials** and browse by section.

Functions and classes named in a guide or a docstring are links. Links that open in the view are purple, with a dotted underline in running text. Links that open a website in your browser are blue, with a solid underline and a ↗ arrow. The exact colors come from your theme. Formulas are drawn as math in VS Code 1.82 or later. The text, code and formulas work offline. Pictures in guides load from the project's GitHub repository.

The official text always comes first. The line under the tabs says where a page comes from:

| Label | Source |
| --- | --- |
| Official documentation | Text written for the project's website, such as docs.python.org, spaCy, CatBoost, Pillow and the PyTorch module pages. It replaces the docstring. If the website leaves an argument out, a folded section shows what the docstring says about it. |
| Official API reference | The website builds this page from the docstring, so the two are the same. If the text only points at another function, the text of that function follows. |
| Built-in documentation | The website does not cover this name, so the page shows the docstring from the package as a last resort. These are mostly internal helpers. |

Every page keeps the same reading aids. Click an argument in your code or in the signature to highlight and open its description. Buttons jump to the parameters, return value and examples where a page has them.

NumPy, pandas, SciPy, scikit-learn, Matplotlib and seaborn have their API reference, whose docstrings are the text of their websites, without user guides. The guides leave out release notes, contributor pages and pages for other programming languages.

The version is shown at the top of each page. Signatures and examples appear where the original package or a bundled syntax card provides them. Lookup is local after installation. Optional indexing imports supported packages in the interpreter you choose.

Cursor lookup follows explicit imports, aliases, direct constructors, and common factories. For everything else it asks the editor's Python support, such as Pylance, for the type and opens the page for it. The editor's own hover appears only when no page is found, as for your own functions. In Jupyter `.ipynb` notebooks, click a symbol while editing or navigate between code cells. In cell navigation mode the view uses the last caret position for that cell, or the first call or symbol when visiting a cell for the first time. Imports and assignments in preceding Python cells are resolved in document order. Edits or moves to those cells update the reference. You can look things up before running a kernel. Search also works when the symbol has not been imported. A saved Obsidian link such as `vscode://faycalki.python-syntax-shelf/search?q=np.where` opens the same search.

## Settings

Set `pythonSyntaxShelf.documentationView.autoOpen` to `false` if you prefer to open the view yourself. Set `pythonSyntaxShelf.documentationView.loadImages` to `false` to keep the pictures in guides from loading over the network.

All languages with a VS Code hover provider can display their normal syntax-highlighted Markdown. Turn off `pythonSyntaxShelf.pythonReference.enabled` to use ordinary hovers for cursor lookups.

## Build

Use Node.js 24 LTS, npm, and Python 3.10+ in the repository root.

```sh
npm ci --ignore-scripts
npm test
npm run release:zip
```

The VSIX is written to the repository root and the complete release kit to `release/`. The [publishing guide](https://github.com/faycalki/vscode-docs-view/blob/master/PUBLISHING.md) covers first-time Marketplace setup and automatic patch releases.

The build expands `reference/bundled.zip` into individually compressed files. The extension reads an index once, then loads documentation bodies on demand. The source [indexer](reference/scripts/build_index.py) lists the covered modules. To update the AI/ML references, change the pinned versions in `scripts/refresh_reference.py` and run it with [uv](https://docs.astral.sh/uv/) installed. If a version changes, run `scripts/documented_names.py` first, so that the names that only the websites list are included. Then set the matching tags in `scripts/refresh_guides.py` and run `uv run scripts/refresh_guides.py` to rebuild the guides. Package licenses are in [reference/licenses](reference/licenses). The original extension is available at [mattbierner/vscode-docs-view](https://github.com/mattbierner/vscode-docs-view).
