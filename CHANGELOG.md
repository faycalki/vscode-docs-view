# Change Log

## 0.7.0 — Built-in text as the last resort

- The cursor finds the documentation page in far more code. It now covers methods with several signatures such as `df.fillna`, methods that come from a base class, columns such as `df["a"].value_counts()`, results of calls, chains over several lines, `self.layer`, `super().__init__()` and strings. Before, these showed the editor's own hover with the built-in docstring. The view asks the editor's Python support for types and then opens the bundled page.
- The editor's hover no longer appears while a page is being looked up. It is shown only when no page is found, as for your own functions.
- Fitted attributes such as `clf.best_params_` open the page of their class at that attribute.
- Texts that only point elsewhere, such as "Refer to numpy.mean for full documentation" or "In-place version of Tensor.add", are followed by the full text they point to. This affects about 5,000 pages.
- Python's library reference is much fuller. About 5,900 names were added with their docs.python.org text, such as `parser.parse_args`, `os.environ`, `math.pi`, `urllib.request`, `socket` and `logging.handlers`.
- Added about 990 names that the AI/ML projects document outside their public modules, such as `LightningCLI`, `optax.nadamw`, the statsmodels result classes and the attributes of Pillow images.
- Every library was compared with its own documentation, page by page and name by name, and what was missing is now included:
  - User guides, tutorials and example galleries of NumPy, pandas, SciPy, scikit-learn, Matplotlib and seaborn, which had only their API reference: about 1,470 pages. The seaborn functions show the examples of the website.
  - About 690 more pages for the other libraries, such as the torchaudio tutorials, the metric cards of Evaluate, the example pages of XGBoost, imbalanced-learn and Sentence Transformers, JAX Pallas, the Python FAQ, and the constants of OpenCV by group. The guides now have 7,477 pages.
  - About 7,150 names, such as the constants of OpenCV, TensorFlow and `scipy.constants`, `tf.raw_ops`, `nltk.corpus.stopwords`, `matplotlib.widgets`, `Axes3D.plot_surface`, `pandas.api.types`, `Styler`, `IterativeImputer`, `Trainer.test` of Lightning, `umap.plot` and `xgboost.spark`. The catalog has 110,298 entries.
- Guides keep more of their text: cards, boxes written in HTML, the code of plots, and Python sessions inside notes and lists, which could run together as prose.
- Sentences between the examples of a docstring read as text with links instead of code.
- About 3,000 pages that were labeled "Built-in documentation" are now matched with the official documentation, which lists them under another name. `import transformers` and other library names open the project's own introduction.

## 0.6.1 — Web links stand apart

- Links to websites are easy to tell from links that open another page in the view. Web links are blue with a solid underline and a ↗ arrow, and hovering over one shows the site it opens. Links within the view are purple, with a dotted underline in running text. The exact colors come from your theme.

## 0.6.0 — Official documentation first

- Official website text now replaces the built-in docstring wherever it exists. Docstrings appear only for names that the website does not cover, or for arguments that it leaves out. The top of each page says which one you are reading.
- Python's standard library shows the text and signatures of docs.python.org, with the library reference, tutorial, how-tos and language reference. This covers most of its entries, including inherited methods.
- Module pages such as `torch.nn.functional`, `PIL.Image` and `keras.layers` open with the project's own page, with a summary next to each function.
- Argument highlighting works on every kind of page. Official pages for spaCy, CatBoost and Pillow have parameter rows, clickable signatures and section buttons again.
- If an argument has no entry of its own, the passage that explains it is highlighted. Arguments described only by a base class show that description.
- More docstring styles have parameter rows: Sphinx fields (NLTK), Doxygen (OpenCV), bullet lists and Matplotlib property lists.
- Fixed parameters that went missing in 0.5.0 when a description contained its own example, as in `fastica` and `contour`.
- Cursor lookup follows names assigned from a call that spans several lines.
- Long guides have an "On this page" outline.
- Added the Keras API guide pages.

## 0.5.0 — AI/ML libraries and page navigation

- Added full offline references for PyTorch and 37 more AI/ML libraries, including TensorFlow, Keras, JAX, the Hugging Face stack, XGBoost, LightGBM, spaCy and OpenCV. The catalog grew from 35,094 to 96,226 entries.
- Added 4,926 pages of official guides, tutorials and hand-written API pages for those libraries, such as the PyTorch notes and tutorials, the Transformers model and task guides, and the Keras examples. They are searchable, offline, and linked with the functions and classes they mention.
- Formulas are drawn as math, and functions and classes named in documentation are links.
- Every part of a dotted name is a link. From `torch.nn.functional.relu`, click `functional` to open the module.
- Module pages list their submodules, classes and functions. Class pages list their members and base classes.
- Back, forward and up buttons, with Alt+Left, Alt+Right and Alt+Up. Cursor and Search keep separate histories and reading positions.
- Cursor lookup follows re-exports, inherited methods, `tf.keras`, `pytorch_lightning`, `from_pretrained` and common tensor chains.
- Code fences, doctests and Hugging Face argument lists are formatted.
- Index Python Environment covers the same libraries, and a library that fails to import no longer stops the others.

## 0.4.1 — Marketplace icon

- Added original Syntax Shelf artwork for the Marketplace listing.

## 0.4.0 — Python Syntax Shelf

- The new Marketplace ID is `faycalki.python-syntax-shelf`. The release workflow reads the installer name from the manifest.
- Cursor keeps the last documented symbol or editor hover when a file or notebook cell has no documentation.
- Search results open in their own tab and remain available while editing. Select Cursor to follow the editor again.

## 0.3.0 — Automatic Documentation and Jupyter notebooks

- Reveal the view on startup and when editing resumes, while preserving keyboard focus.
- Track notebook cell navigation, caret positions, and changes to imports in earlier cells.
- Label classes, functions, methods and attributes. Link members to their owning class.
- Link signatures and named arguments to parameter descriptions and add section shortcuts.

## 0.2.0 — Offline Python reference

- Added versioned, cursor-following Python and data science references, with signatures, parameters and examples.
- Added keyboard search, autocomplete, notebook import resolution, and optional interpreter-specific indexing.
- Kept the original Documentation view, hover rendering, pinning, and live/sticky modes.

## 0.1.0 - January 19, 2024
- Update Shiki versions. Thanks @bricker!
- Run dompurify over rendered content.

## 0.0.11 - May 11, 2022
- Add support for D and Zig. Thanks @ryuukk!
- Add support for OCaml. Thanks @Khady!
- Pick up latest `marked` version.

## 0.0.10 - April 3, 2021
- Fix highlighting of php blocks. Thanks @ctf0!

## 0.0.9 - February 5, 2021
- Improve foreground color fallback for themes that don't specify a theme type.

## 0.0.8 - December 15, 2020
- Improve title if docs view is moved into its own view container. Thanks @Saddiel!

## 0.0.7 - October 26, 2020
- Strip html in doc content. This better matches what VS Code's hovers do.
- Fix extra calls to the `vscode.executeHoverProvider` command being made if the cursor is not on a word.

## 0.0.6 - October 20, 2020
- Handle themes that use comments in their source.
- Treat code blocks as if they are of the source document's language by default.

## 0.0.5 - October 19, 2020
- Fix default colors for some dark and light themes.

## 0.0.4 - October 16, 2020
- Enable syntax highlighting for Haskell. Thanks @serras!
- Add explicit extension kind for remote cases (preferring UI).

## 0.0.2 - September 29, 2020
- Fix bundling for publish.
- Extension metadata fixes.

## 0.0.1 - September 29, 2020
- Initial release
