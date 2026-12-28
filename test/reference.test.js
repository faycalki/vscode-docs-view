'use strict';
const test = require('node:test'),
  assert = require('node:assert/strict'),
  path = require('node:path');
const { Catalog } = require('../reference/catalog');
const {
  resolve,
  analyze,
  keywordCall,
  cellStart
} = require('../reference/python-symbols');
const { fromEditor, moduleOf, receiverAt } = require('../reference/editor-symbols');
const { formatEntry } = require('../reference/format');
let c;
test.before(async () => {
  c = await Catalog.load(path.join(__dirname, '../reference/data'));
});
function document(text) {
  return { version: 1, getText: () => text };
}
function at(source, prior = []) {
  const offset = source.indexOf('|'),
    prefix = source.slice(0, offset).split('\n');
  assert.notEqual(offset, -1);
  return resolve(
    document(source.replace('|', '')),
    { line: prefix.length - 1, character: prefix.at(-1).length },
    c,
    prior.map(document)
  )?.name;
}
test('aliases, submodules, from imports and cursor component', () => {
  assert.equal(at('import numpy as n\nn.wh|ere(x)'), 'numpy.where');
  assert.equal(at('from numpy import where as pick\npi|ck(x)'), 'numpy.where');
  assert.equal(
    at('from sklearn.model_selection import (\n train_test_split as split,\n)\nspli|t(x)'),
    'sklearn.model_selection.train_test_split'
  );
  assert.equal(at('import scipy.stats\nscipy.stats.tte|st_ind(a,b)'), 'scipy.stats.ttest_ind');
  assert.equal(at('import numpy as np\nnp.where|(ok)'), 'numpy.where');
  assert.equal(at('import numpy as np\nnp.li|nalg.solve(a,b)'), 'numpy.linalg');
});
test('receiver provenance, chains, annotations and preceding notebook cells', () => {
  assert.equal(
    at('from sklearn.linear_model import LinearRegression as LR\nreg=LR()\nreg.fi|t(X,y)'),
    'sklearn.linear_model.LinearRegression.fit'
  );
  assert.equal(
    at("import pandas as pd\ndf=pd.read_csv('data.csv')\ndf.groupby('x').me|an()"),
    'pandas.api.typing.DataFrameGroupBy.mean'
  );
  assert.equal(
    at(
      'from sklearn.linear_model import LinearRegression as LR\nmodel=LR().fit(X,y)\nmodel.pre|dict(X)'
    ),
    'sklearn.linear_model.LinearRegression.predict'
  );
  assert.equal(
    at('import matplotlib.pyplot as plt\nfig, ax=plt.subplots()\nax.pl|ot(x,y)'),
    'matplotlib.axes.Axes.plot'
  );
  assert.equal(
    at('df.gr|oupby(x)', ['import pandas as pd', 'df = pd.DataFrame()']),
    'pandas.DataFrame.groupby'
  );
  assert.equal(
    at('import pandas as pd\ndef f(x: pd.Series):\n    return x.me|an()'),
    'pandas.Series.mean'
  );
  assert.equal(at('import seaborn as sns\nsns.heat|map(x)'), 'seaborn.heatmap');
});
test('comments, strings, unsupported receivers and local names defer to the editor', () => {
  for (const s of [
    '# np.wh|ere()',
    '"""\nimport numpy as np\nnp.wh|ere(x)\n"""',
    'import numpy as np\nx="np.wh|ere()"',
    'model.fi|t(X,y)',
    'def where(x):\n    pass\nwh|ere(y)',
    'import numpy as np\nnp = something_else()\nnp.wh|ere(x)',
    'import numpy as np\ndef f(np):\n    return np.wh|ere(x)'
  ])
    assert.equal(at(s), undefined, s);
  assert.equal(at('le|n(x)'), 'builtins.len');
  assert.equal(at('i|f x:\n    pass'), 'Python: if');
});
// A language server that knows where the names in the code are defined. Rows of the code are found by their text.
async function through(source, { definition = {}, type = {}, hover = {}, files = {} }) {
  const offset = source.indexOf('|'),
    text = source.replace('|', ''),
    lines = text.split('\n'),
    prefix = source.slice(0, offset).split('\n');
  const wordOf = ({ line, character }) => /^\w+/.exec(lines[line].slice(character))?.[0];
  const place = (found) =>
    [found || []].flat().map((spot) => {
      const [path, row] = spot.split('#');
      return { path, line: (path === 'here' ? lines : files[path] || []).findIndex((line) => line.includes(row)) };
    });
  const found = await fromEditor({
    doc: document(text),
    pos: { line: prefix.length - 1, character: prefix.at(-1).length },
    catalog: c,
    editor: {
      places: async (kind, pos) => place((kind === 'type' ? type : definition)[wordOf(pos)]),
      hover: async (pos) => hover[wordOf(pos)] || '',
      read: async ({ path }) => (path === 'here' ? lines : files[path] || [])
    }
  });
  return found && found.entry.name + (found.parameter ? ' #' + found.parameter : '');
}
const SITE = '/p/lib/python3.12/site-packages/';
const FILES = {
  [SITE + 'pandas/core/generic.py']: ['class NDFrame:', '    @overload', '    def fillna(self, value): ...', '', '    @overload', '    def fillna(self, value, inplace): ...'],
  [SITE + 'pandas/core/frame.py']: ['class DataFrame(NDFrame):', '    def reset_index(self): ...'],
  [SITE + 'sklearn/ensemble/_forest.py']: ['class BaseForest:', '    def fit(self, X, y):', '        if X:', '            self.estimators_ = []', 'class RandomForestClassifier(BaseForest):'],
  [SITE + 'torch/_tensor.py']: ['class Tensor:', '    def backward(self): ...'],
  [SITE + 'torch/nn/modules/module.py']: ['class Module:', '    def __init__(self): ...', '    def eval(self): ...'],
  [SITE + 'torch/nn/modules/linear.py']: ['class Linear(Module):'],
  '/ext/dist/typeshed-fallback/stdlib/builtins.pyi': ['class str:', '    def split(self, sep): ...', '    def split(self): ...']
};
test('the types that the editor knows lead to the official page', async () => {
  const know = (rest) => ({ files: FILES, ...rest });
  const generic = [SITE + 'pandas/core/generic.py#fillna(self, value)', SITE + 'pandas/core/generic.py#inplace'];
  const frame = { df: SITE + 'pandas/core/frame.py#class DataFrame' };
  // Overloads, base classes and columns.
  assert.equal(await through('df = load()\ndf.fil|lna(0)', know({ definition: { fillna: generic }, type: frame })), 'pandas.DataFrame.fillna');
  assert.equal(await through('df = load()\ndf["a"].fil|lna(0)', know({ definition: { fillna: generic }, type: frame })), 'pandas.Series.fillna');
  assert.equal(await through('df = load()\ndf[["a", "b"]].fil|lna(0)', know({ definition: { fillna: generic }, type: frame })), 'pandas.DataFrame.fillna');
  const forest = { definition: { fit: SITE + 'sklearn/ensemble/_forest.py#def fit', estimators_: SITE + 'sklearn/ensemble/_forest.py#self.estimators_' },
    type: { model: SITE + 'sklearn/ensemble/_forest.py#class RandomForestClassifier' } };
  assert.equal(await through('model = make()\nmodel.fi|t(X, y)', know(forest)), 'sklearn.ensemble.RandomForestClassifier.fit');
  assert.equal(await through('model = make()\nmodel.estim|ators_', know(forest)), 'sklearn.ensemble.RandomForestClassifier #estimators_');
  // Results of calls, chains over several lines, inherited constructors and the user's own variables.
  assert.equal(await through('loss = f(x)\nloss.back|ward()', know({ definition: { backward: SITE + 'torch/_tensor.py#def backward' } })), 'torch.Tensor.backward');
  assert.equal(await through('(a ** 2).su|m()', know({ definition: { sum: SITE + 'torch/_C/__init__.pyi#def sum' }, hover: { sum: '```python\ndef sum()\n```\n---\nOther words.' },
    files: { [SITE + 'torch/_C/__init__.pyi']: ['class TensorBase:', '    def sum(self): ...'] } })), 'torch.Tensor.sum');
  assert.equal(await through('(\n  load("a")\n  .reset_in|dex()\n)', know({ definition: { reset_index: SITE + 'pandas/core/frame.py#def reset_index' },
    hover: { load: '```python\n(function) def load(path) -> DataFrame\n```' } })), 'pandas.DataFrame.reset_index');
  assert.equal(await through('class Net(Module):\n  def __init__(self):\n    super().__in|it__()', know({ definition: { __init__: SITE + 'torch/nn/modules/module.py#def __init__' } })), 'torch.nn.Module');
  assert.equal(await through('self.fc = make()\nself.f|c', know({ definition: { fc: 'here#self.fc = make' }, type: { fc: SITE + 'torch/nn/modules/linear.py#class Linear' } })), 'torch.nn.Linear');
  assert.equal(await through('name = f()\nname.spl|it(",")', know({ definition: { split: ['/ext/dist/typeshed-fallback/stdlib/builtins.pyi#split(self, sep)',
    '/ext/dist/typeshed-fallback/stdlib/builtins.pyi#split(self):'] } })), 'builtins.str.split');
  assert.equal(await through('wh|ere(x)', know({ definition: { where: SITE + 'numpy/_core/multiarray.py#' } })), 'numpy.where');
  assert.equal(await through('si|n(x)', know({ definition: { sin: SITE + 'jax/_src/lax/lax.py#' } })), 'jax.lax.sin');
  // Without types, a name counts only when a library that the code imports gives it one meaning.
  assert.equal(await through('import matplotlib.pyplot as plt\naxes[0].set_ti|tle("a")', know({ hover: { set_title: '```python\n(function) set_title: Any\n```' } })), 'matplotlib.axes.Axes.set_title');
});
test('the text of the editor stays for the user\'s own code and for unknown libraries', async () => {
  const own = { definition: { fit: 'here#def fit' }, hover: { fit: '```python\n(function) def fit(x)\n```\n---\nMine.' } };
  assert.equal(await through('def fit(x):\n  "Mine."\nfi|t(1)', own), null);
  assert.equal(await through('def fit(x):\n  return x.fi|t', {}), null);
  assert.equal(await through('import pandas\nimport other\nother.gro|upby(1)', {}), null);
  assert.equal(await through('import torch\nf(x).sp|lit(",")', {}), null);
  assert.equal(await through('n = 1\nn|', { definition: { n: 'here#n = 1' }, type: { n: '/ext/typeshed/stdlib/builtins.pyi#class int' }, files: { '/ext/typeshed/stdlib/builtins.pyi': ['class int:'] } }), null);
  assert.equal(await through('x.g|et()', { definition: { get: SITE + 'requests/api.py#def get' }, files: { [SITE + 'requests/api.py']: ['def get(url): ...'] } }), null);
  // Several estimators have a method called fit. Its base class alone does not say which one is meant.
  assert.equal(await through('x.fi|t()', { definition: { fit: SITE + 'sklearn/base.py#def fit' }, files: { [SITE + 'sklearn/base.py']: ['class Mixin:', '    def fit(self): ...'] } }), null);
  assert.equal(moduleOf('/project/numpy/multiarray.py'), null);
  assert.equal(moduleOf('c:\\Python312\\Lib\\json\\__init__.py'), 'json');
  assert.equal(moduleOf('/e/ms-python.vscode-pylance/dist/bundled/stubs/sklearn/base.pyi'), 'sklearn.base');
  assert.equal(moduleOf('/v/site-packages/pandas-stubs/core/frame.pyi'), 'pandas.core.frame');
  assert.deepEqual(receiverAt(['a = f(', '  x)[0]', '  .mean()'], { line: 2, character: 4 }),
    { position: { line: 0, character: 4 }, name: 'f', suffix: 'item', several: false });
});
test('offline search, signatures, bodies and environment-independent counts', async () => {
  assert.equal(c.packs.filter((p) => p.kind !== 'guides').reduce((sum, pack) => sum + pack.count, 0), 110298);
  for (const [query, expected] of [
    ['np.where', 'numpy.where'],
    ['df.groupby', 'pandas.DataFrame.groupby'],
    ['sns.heatmap', 'seaborn.heatmap'],
    ['train_test_split', 'sklearn.model_selection.train_test_split']
  ])
    assert.equal(c.search(query).entries[0].name, expected);
  assert.match(c.names.get('numpy.where').sig, /condition/);
  assert.match(await c.body('numpy.where'), /Examples/);
  assert.match(c.names.get('sklearn.metrics.ConfusionMatrixDisplay.plot').sig, /xticks_rotation/);
  assert.match(await c.body('sklearn.metrics.ConfusionMatrixDisplay.plot'), /vertical/);
});

test('notebooks find the closest preceding binding even fifty cells back', () => {
  const cells = ['import numpy as lib', ...Array(50).fill('pass')];
  assert.equal(at('lib.wh|ere(x)', cells), 'numpy.where');
  assert.equal(at('lib.wh|ere(x)', [...cells, 'lib = other()']), undefined);
  assert.equal(at('le|n(x)', cells), 'builtins.len');
  const doc = document('# Notes\n\nresult = np.where(mask, a, b)');
  assert.deepEqual(cellStart(doc), { line: 2, character: 12 });
});

test('named arguments identify their innermost call across lines', () => {
  const code = 'coefplot.plot(\n  cmap=choose("x,y", options=[1,2]),\n  xticks_rotation="vertical"\n)';
  const lines = analyze(document(code)).lines;
  assert.deepEqual(keywordCall(lines, { line: 2, character: 8 }), {
    parameter: 'xticks_rotation',
    position: { line: 0, character: 9 }
  });
  assert.deepEqual(keywordCall(lines, { line: 1, character: 23 }), {
    parameter: 'options',
    position: { line: 1, character: 7 }
  });
  for (const text of ['n = 4', 'plot(x == 3)', 'def func(key=4):', 'f("key=3")', 'f(a, # key=2)']) {
    const line = analyze(document(text)).lines;
    assert.equal(
      keywordCall(line, { line: 0, character: Math.max(0, text.search(/(?:key|x|n) ?=/)) }),
      null,
      text
    );
  }
});

test('documentation distinguishes the owning class, method and attribute', async () => {
  for (const [name, owner, kind] of [
    ['sklearn.metrics.ConfusionMatrixDisplay.plot', 'sklearn.metrics.ConfusionMatrixDisplay', 'Method'],
    ['numpy.ndarray.shape', 'numpy.ndarray', 'Attribute'],
    ['pandas.Series.str.contains', 'pandas.Series', 'Method'],
    ['torch.nn.Linear', undefined, 'Class']
  ]) {
    const page = formatEntry(c.names.get(name), await c.body(name), c);
    assert.equal(page.owner, owner);
    assert.ok(page.html.includes('class="ref-kind">' + kind + '<'));
  }
  const e = c.names.get('sklearn.metrics.ConfusionMatrixDisplay.plot');
  const html = formatEntry(e, await c.body(e.name), c).html;
  assert.match(html, /data-param-jump="xticks_rotation"/);
  assert.match(html, /data-params="xticks_rotation"/);
  assert.match(html, /data-section-jump="\d+">Examples</);
});

test('parameter groups, Google-style arguments and literal HTML survive rendering', () => {
  const e = { ...c.names.get('numpy.where'), sig: 'np.where(x, y, flag=True)' };
  const body =
    'Parameters\n----------\nx, y : array_like\n    Inputs <unsafe>.\nArgs:\n    flag (bool): Whether to use `x`.\n    path: Path to <file>.\nReturns:\n    Value.\nNotes\n-----\n<script>escape()</script>';
  const html = formatEntry(e, body, c).html;
  assert.match(html, /data-params="x y"/);
  assert.match(html, /<span class="ref-type">array_like<\/span>/);
  assert.match(html, /<dd>Whether to use <code>x<\/code>\.<\/dd>/);
  assert.match(html, /<dd>Path to &lt;file&gt;\.<\/dd>/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
});

test('workspace indexes from 0.2 inherit kinds without rebuilding', async (t) => {
  const fs = require('node:fs/promises');
  const os = require('node:os');
  const { gzipSync } = require('node:zlib');
  const local = await fs.mkdtemp(path.join(os.tmpdir(), 'docs-view-legacy-'));
  t.after(() => fs.rm(local, { recursive: true, force: true }));
  const pack = {
    id: 'numpy',
    label: 'NumPy',
    version: 'old-local',
    kind: 'docstrings',
    chunk: 64,
    count: 2
  };
  await fs.writeFile(path.join(local, 'catalog.json'), JSON.stringify({ schema: 1, packs: [pack] }));
  const rows = [
    ['numpy.ndarray.shape', 'arr.shape', 'Shape.', 0, '', null],
    ['numpy.old_name', '', 'Old symbol.', 1, '', null]
  ];
  await fs.writeFile(path.join(local, 'numpy.index.gz'), gzipSync(JSON.stringify(rows)));
  const catalog = await Catalog.load(path.join(__dirname, '../reference/data'), local);
  assert.equal(catalog.names.get('numpy.ndarray.shape').kind, 'attribute');
  assert.equal(catalog.names.get('numpy.ndarray.shape').pack.version, 'old-local');
  assert.equal(catalog.names.get('numpy.old_name').kind, 'symbol');
});

test('the AI and ML packs document the names people import', async () => {
  for (const name of [
    'torch.nn.functional.relu', 'torch.nn.functional.scaled_dot_product_attention', 'torch.Tensor.view',
    'torch.utils.data.DataLoader', 'torch.distributed.init_process_group', 'torchvision.models.resnet50',
    'torchaudio.transforms.MelSpectrogram', 'lightning.LightningModule', 'torchmetrics.Accuracy', 'timm.create_model',
    'einops.rearrange', 'transformers.pipeline', 'transformers.BertModel.forward', 'datasets.Dataset.map',
    'tokenizers.Tokenizer.encode', 'accelerate.Accelerator.prepare', 'peft.LoraConfig', 'diffusers.DiffusionPipeline',
    'huggingface_hub.hf_hub_download', 'safetensors.torch.save_file', 'evaluate.load', 'trl.SFTTrainer',
    'sentence_transformers.SentenceTransformer.encode', 'tensorflow.GradientTape', 'keras.layers.Dense',
    'jax.numpy.where', 'flax.nnx.Linear', 'optax.adam', 'xgboost.XGBClassifier.fit', 'lightgbm.train',
    'catboost.CatBoostClassifier.fit', 'statsmodels.api.OLS', 'imblearn.over_sampling.SMOTE', 'optuna.create_study',
    'shap.TreeExplainer', 'umap.UMAP.fit_transform', 'nltk.word_tokenize', 'spacy.load', 'skimage.filters.gaussian',
    'cv2.cvtColor', 'PIL.Image.open', 'onnx.helper.make_node', 'onnxruntime.InferenceSession'
  ]) {
    const e = c.names.get(name);
    assert.ok(e?.sig, name);
    assert.ok((await c.body(name)).length > 20, name);
  }
});

test('cursor lookup follows re-exports, inherited members and moved packages', () => {
  for (const [code, name] of [
    ['import torch.nn.functional as F\nF.re|lu(x)', 'torch.nn.functional.relu'],
    ['import torch.nn.functional as F\nF|.relu(x)', 'torch.nn.functional'],
    ['from torch.nn.modules.linear import Linear\nLin|ear(2, 3)', 'torch.nn.Linear'],
    ['from torch import nn\nlayer = nn.Linear(2, 3)\nlayer.state_|dict()', 'torch.nn.Module.state_dict'],
    ['import torch\nx = torch.randn(3).view(-1)\nx.su|m()', 'torch.Tensor.sum'],
    ['import tensorflow as tf\ntf.keras.layers.De|nse(4)', 'keras.layers.Dense'],
    ['from tensorflow import keras\nm = keras.Sequential()\nm.fi|t(x)', 'keras.Model.fit'],
    ['"a, b".spl|it(",")', 'builtins.str.split'],
    ['import torch\nx.to(torch.floa|t32)', 'torch:tensor_attributes'],
    ['import pytorch_lightning as pl\npl.Trai|ner()', 'lightning.Trainer'],
    ['from transformers import AutoTokenizer\nt = AutoTokenizer.from_pretrained("x")\nt.apply_chat_temp|late(m)',
      'transformers.PreTrainedTokenizerBase.apply_chat_template'],
    ['from transformers import AutoModelForCausalLM as A\nm = A.from_pretrained("x")\nm.gener|ate()',
      'transformers.GenerationMixin.generate']
  ]) assert.equal(at(code), name, code);
  assert.equal(c.find('transformers.models.bert.modeling_bert.BertModel').name, 'transformers.BertModel');
  for (const [query, name] of [
    ['nn.Linear.state_dict', 'torch.nn.Module.state_dict'],
    ['tf.keras.layers.Dense', 'keras.layers.Dense'],
    ['torch.nn.modules.linear.Linear', 'torch.nn.Linear'],
    ['relu', 'torch.nn.functional.relu'],
    ['jnp.where', 'jax.numpy.where']
  ]) assert.equal(c.search(query).entries[0].name, name, query);
});

test('every part of a dotted name opens a page, and modules list their contents', async () => {
  const show = async (name) => formatEntry(c.names.get(name), await c.body(name), c);
  const relu = await show('torch.nn.functional.relu');
  assert.equal(relu.parent, 'torch.nn.functional');
  for (const path of ['torch', 'torch.nn', 'torch.nn.functional'])
    assert.ok(relu.html.includes('data-ref-open="' + path + '"'), path);
  assert.ok(!relu.html.includes('data-ref-open="torch.nn.functional.relu"'));
  const functional = await show(relu.parent);
  assert.match(functional.html, /class="ref-kind">Module</);
  assert.match(functional.html, /data-ref-open="torch\.nn\.functional\.relu"/);
  assert.match((await show('torch.nn.Linear')).html, /Inherits from <button data-ref-open="torch\.nn\.Module"/);
  assert.equal((await show('torch')).parent, undefined);
  assert.equal((await show('Python: list comprehension')).parent, undefined);
  for (const e of c.entries) {
    if (c.parentOf(e)) assert.ok(c.names.has(c.parentOf(e)), e.name);
    else assert.ok(e.topic || !e.name.includes('.'), e.name);
  }
});

test('Hugging Face argument lists keep their names, types and trailing notes', () => {
  const e = { ...c.names.get('torch.nn.Linear'), sig: 'f(model, sizes)' };
  const html = formatEntry(e, 'Intro.\n\nArgs:\n    model ([`Module`] or `str`, *optional*):\n        The model.\n\n        <Tip>\n\n        A tip.\n\n        </Tip>\n' +
    '    sizes (`tuple`, *optional*, defaults to `(1, 2)`): The sizes.\n\nImportant: keep this.', c).html;
  assert.match(html, /data-params="model"><dt><strong>model<\/strong><span class="ref-type"><a [^>]*><code>Module<\/code><\/a> or/);
  assert.match(html, /optional, defaults to <code>\(1, 2\)<\/code><\/span><\/dt><dd>The sizes\.<\/dd>/);
  assert.match(html, /A tip\./);
  assert.doesNotMatch(html, /Tip&gt;/);
  assert.match(html, /<div class="ref-prose">Important: keep this\.<\/div>/);
});

test('fenced code, doctests and directives read as code and notes', () => {
  const e = c.names.get('torch.nn.Linear');
  const html = formatEntry(e, 'Intro.\n\n.. note:: Mind the shape.\n\n>>> f(1)\n2\n\nAfter.\n\nExample::\n\n' +
    '```python\nReturns:\nx = "<b>"\n```\n\nReturns:\n    A tensor.', c).html;
  assert.match(html, /Note: Mind the shape\./);
  assert.match(html, /<pre class="ref-example"><code>&gt;&gt;&gt; f\(<span class="ref-literal">1<\/span>\)\n/);
  assert.doesNotMatch(html, /```|<b>/);
  assert.equal(html.match(/<summary>Returns<\/summary>/g).length, 1);
});

const show = async (name) => {
  const e = c.find(name);
  return formatEntry(e, await c.body(e.name), c, await c.related(e.name));
};

test('every AI and ML library brings its official guides, reachable from the library and back', async () => {
  const libraries = new Set(c.packs.filter((p) => p.kind === 'guides').map((p) => p.library));
  const documented = c.packs.filter((p) => p.kind !== 'guides' && !libraries.has(p.id)).map((p) => p.id);
  assert.deepEqual(documented, []);
  const guides = c.entries.filter((e) => e.guide);
  assert.ok(guides.length > 7000, guides.length);
  assert.match((await show('torch')).html, /data-ref-open="torch_tutorials:"/);
  const page = await show('torch:notes/autograd');
  assert.equal(page.title, 'Autograd mechanics');
  assert.equal(page.parent, 'torch:notes');
  assert.match(page.html, /<a href="#" data-ref-open="torch\.Tensor"/);
  assert.match(page.html, /<a href="https:\/\/github\.com\/pytorch\/pytorch\/blob\/v[\d.]+\/docs\/source\/notes\/autograd\.md">/);
  assert.match((await show('torch:notes')).html, /data-ref-open="torch:notes\/autograd"/);
  assert.equal((await show('torch:notes')).parent, 'torch:');
  assert.equal((await show('torch:')).parent, 'torch');
  assert.equal(c.search('autograd mechanics').entries[0].name, 'torch:notes/autograd');
  assert.equal(c.search('torch.nn').entries[0].name, 'torch.nn');
  assert.equal(c.search('what is torch.nn really').entries[0].title, 'What is torch.nn really?');
  assert.ok(c.search('fine-tune bert').entries.some((e) => e.guide));
});

test('symbols list the guides that explain them and show the official text instead of the docstring', async () => {
  const linear = await show('torch.nn.Linear');
  assert.match(linear.html, /<summary>Guides and tutorials<\/summary>.*data-ref-open="torch/);
  const load = (await show('spacy.load')).html;
  assert.match(load, /· Official documentation</);
  assert.ok(!load.includes((await c.body('spacy.load')).split('\n')[0]), 'the docstring is gone');
  assert.match((await show('spacy.schemas.ConfigSchema')).html, /· Built-in documentation</);
  assert.match((await show('torch.nn.Linear')).html, /· Official API reference</);
  assert.equal((await c.related('torch.utils.data')).guides[0].name, 'torch:utils/data');
  const where = await c.related('numpy.where');
  assert.equal(where.official, '');
  assert.equal(where.published, true);
  assert.equal(where.guides[0].name, 'numpy:reference/routines.sort');
  assert.ok((await show('torch.nn.Linear.reset_parameters')).html.includes('used in <code>__init__</code>.'));
});

test('texts that only name another function are followed by its text, and other names of a page share it', async () => {
  const mean = (await show('numpy.ndarray.mean')).html;
  assert.match(mean, /From <button data-ref-open="numpy.mean"[^]*data-params="axis"/);
  // Tensor.add_ is the in-place version of Tensor.add, which points at torch.add.
  assert.match((await show('torch.Tensor.add_')).html, /From <button data-ref-open="torch.add"[^]*data-params="alpha"/);
  assert.match((await show('optax.huber_loss')).html, /· Official API reference</);
  assert.match((await show('huggingface_hub.grant_access')).html, /· Official API reference</);
  assert.match((await show('torchvision.models.ResNet50_Weights')).html, /· Official API reference</);
  assert.match((await show('spacy.tokens.Token.ent_kb_id_')).html, /· Official documentation<[^]*Knowledge base ID/);
  assert.match((await show('PIL.Image.Image.width')).html, /· Official documentation<[^]*Image width, in pixels/);
  for (const name of ['transformers', 'keras', 'spacy', 'lightning', 'xgboost', 'optuna'])
    assert.match((await show(name)).html, /· Official documentation</, name);
  // The website documents these in places that a walk through the package does not reach.
  for (const name of ['optax.nadamw', 'lightning.pytorch.cli.LightningCLI', 'optuna.logging.set_verbosity', 'statsmodels.regression.linear_model.RegressionResults'])
    assert.match((await show(name)).html, /· Official API reference</, name);
});

test('names that the first catalogs lacked have a page', async () => {
  for (const [name, text] of [
    ['cv2.COLOR_BGR2GRAY', /RGB\/BGR and grayscale[^]*ColorConversionCodes/],
    ['scipy.constants.c', /299792458[^]*Speed of light in vacuum/],
    ['tensorflow.raw_ops.Add', /Returns x \+ y element-wise/],
    ['nltk.corpus.stopwords', /NLTK/],
    ['lightning.pytorch.trainer.trainer.Trainer.test', /evaluation epoch over the test set/],
    ['mpl_toolkits.mplot3d.axes3d.Axes3D.plot_surface', /Create a surface plot/],
    ['PIL.Image.LANCZOS', /Lanczos filter|LANCZOS/],
    ['sklearn.impute.IterativeImputer', /Multivariate imputer/],
    ['pandas.io.formats.style.Styler.format', /Format the text display value/],
    ['seaborn.barplot', /With long data, assign x and y to group/]
  ]) assert.match((await show(name)).html.replace(/<[^>]+>/g, ''), text, name);
  assert.equal(c.search('IterativeImputer').entries[0].name, 'sklearn.impute.IterativeImputer');
  assert.equal(c.search('split-apply-combine').entries[0].pack.id, 'pandas_guide');
  assert.match((await show('scipy:reference/optimize.minimize-bfgs')).html, /gtol/);
  // The plain operations of TensorFlow repeat functions that have friendlier names.
  assert.ok(!c.search('conv2d').entries.slice(0, 8).some((e) => e.name.includes('raw_ops')));
});

test('sentences between the examples of a docstring are text with links', async () => {
  const bars = (await show('seaborn.barplot')).html;
  assert.match(bars, /<div class="ref-prose">Use <[^>]*data-ref-open="seaborn\.catplot"/);
  assert.match(bars, /<pre class="ref-example"><code>&gt;&gt;&gt; sns\.barplot/);
  const e = c.names.get('numpy.where');
  const html = formatEntry(e, 'Intro.\n\nExamples\n--------\nFirst, print the value:\n\n>>> print(x)\none\n\nTwo\n>>> y\n1', c).html;
  assert.match(html, /<div class="ref-prose">First, print the value:<\/div><pre class="ref-example"><code>/);
  assert.match(html, /one\n\nTwo\n/);
});

test('no guide shows leftovers of its markup', async () => {
  const left = [];
  for (const e of c.entries.filter((e) => e.guide && e.doc >= 0)) {
    const text = (await c.body(e.name)).replace(/```[^]*?```|`[^`\n]*`/g, '');
    if (/##SUBST##|[\ue000-\uf8ff](?=ref|doc|class)|^\.\. [\w-]+::/m.test(text)) left.push(e.name);
  }
  assert.deepEqual(left, []);
});

test('the standard library shows the text and signatures of docs.python.org', async () => {
  const parser = (await show('argparse.ArgumentParser.add_argument')).html;
  assert.match(parser, /· Official documentation<[^]*\[<[^>]*data-param-jump="action"[^]*data-params="action"/);
  const dumps = (await show('json.dumps')).html;
  assert.match(dumps, /data-param-jump="indent"[^]*<summary>Arguments that only the docstring describes<[^]*data-param-mention="indent"/);
  assert.match((await show('builtins.open')).html, /<em data-param-mention="newline">newline<\/em>/);
  assert.match((await show('builtins.dict')).html, /ref-signature"><code>dict\([^]*\ndict\([^]*iterable[^]*<\/pre>/);
  assert.match((await show('re')).html, /regular expression matching operations/);
  assert.equal(c.names.get('python:json').title, 'json — JSON encoder and decoder');
  // Methods, constants and modules that have no docstring, or that few programs use.
  for (const name of ['argparse.ArgumentParser.parse_args', 'os.environ', 'math.pi', 'socket.socket.recv', 'urllib.request.urlopen',
    'subprocess.Popen.returncode', 'asyncio.AbstractEventLoop.run_forever', 'logging.handlers.RotatingFileHandler'])
    assert.match((await show(name)).html, /· Official documentation</, name);
  assert.equal(at('from logging.handlers import RotatingFileHandler as R\nh = R("a")\nh.setLe|vel(1)'), 'logging.FileHandler.setLevel');
  assert.equal(c.search('add').entries.slice(0, 5).some((e) => e.name.startsWith('ast.')), false);
  assert.match((await show('asyncio.StreamReaderProtocol')).html, /· Built-in documentation</);
  assert.match((await show('enum.StrEnum.center')).html, /· Official documentation<[^]*Return centered in a string/);
});

test('calls and parameters that span several lines are followed', () => {
  const start = 'from catboost import CatBoostClassifier\nimport torch\n';
  assert.equal(at(start + 'clf = CatBoostClassifier(\n    iterations=100,\n    learning_rate=0.1,\n)\nclf.f|it(X, y)'), 'catboost.CatBoostClassifier.fit');
  assert.equal(at(start + 'clf = CatBoostClassifier(iterations=1,\n                         depth=2)\nclf.f|it(X)'), 'catboost.CatBoostClassifier.fit');
  assert.equal(at(start + 'def f(\n    x: torch.Tensor,\n    y=1,\n):\n    return x.su|m()'), 'torch.Tensor.sum');
  // A statement that is still being typed does not hide the ones below it.
  assert.equal(at(start + 'print(\nclf = CatBoostClassifier()\nclf.f|it(X)'), 'catboost.CatBoostClassifier.fit');
  // The caret inside the call still sees the names above it.
  assert.equal(at(start + 'x = torch.zeros(2)\ny = foo(\n    x.su|m(),\n)'), 'torch.Tensor.sum');
});

test('official pages keep parameter rows, section shortcuts and clickable arguments', async () => {
  for (const [name, param] of [
    ['spacy.load', 'exclude'], ['catboost.CatBoostClassifier', 'learning_rate'], ['catboost.CatBoostClassifier.fit', 'cat_features'],
    ['PIL.Image.open', 'formats'], ['PIL.Image.Image.resize', 'box'], ['nltk.word_tokenize', 'language'], ['cv2.GaussianBlur', 'ksize']
  ]) {
    const { html } = await show(name);
    assert.match(html, new RegExp('<dl class="ref-definition" tabindex="-1" data-params="(?:\\w+ )*' + param + '[ "]'), name);
    assert.match(html, new RegExp('data-param-jump="' + param + '"'), name);
    assert.match(html, /data-section-jump="\d+">Parameters</, name);
  }
  assert.match((await show('spacy.load')).html, /data-section-jump="\d+">Examples</);
  assert.match((await show('PIL.Image')).html, /· Official documentation<[^]*module provides a class with the same name/);
  assert.match((await show('keras.layers')).html, /data-section="Classes" open>/);
  assert.match((await show('torch.nn.functional')).html, /data-section="Functions">/);
  assert.match((await show('torch.nn.functional')).html, /<code>relu<\/code><\/a> <span class="ref-about">/);
});

test('sections and parameters survive headings inside descriptions, fields, bullets and plain mentions', () => {
  const render = (body, sig = 'f(a, b=1, c=2)', related) =>
    formatEntry({ ...c.names.get('numpy.where'), sig, summary: '' }, body, c, related).html;
  const nested = render('Parameters\n----------\na : int\n    First.\n    Example::\n\n        f(1)\n\nb : int\n    Second.\n\n  Examples\n  --------\n  >>> f(1)');
  assert.deepEqual([...nested.matchAll(/data-params="(\w+)"/g)].map((m) => m[1]), ['a', 'b']);
  assert.equal(nested.match(/<details/g).length, 2);
  const fields = render('Text.\n\n:param int a: First\nand more.\n:param b: Second\n:type b: str\n:return: a value\n\nAfter.');
  assert.match(fields, /data-params="a"[^]*?ref-type">int<[^]*?First\s+and more\.[^]*?data-params="b"[^]*?>str<[^]*?<summary>Returns/);
  assert.match(fields, /After\./);
  const doxygen = render('.   Blurs.\n.   @param a input\n    * @param b size\n    * of it\n    * @return image'.replace(/^\. {3}/gm, ''));
  assert.match(doxygen, /data-params="a"[^]*data-params="b"[^]*size\s+of it/);
  const mentioned = render('Use *a* and ``c``.');
  assert.match(mentioned, /<em data-param-mention="a">a<\/em> and <code data-param-mention="c">c<\/code>/);
  assert.match(mentioned, /data-param-jump="a"/);
  assert.match(mentioned, /<span data-param="b">b<\/span>/);
  const base = { entry: c.names.get('numpy.where'), body: 'Args:\n    b (int): From the base.\n    z: Unused.' };
  const inherited = render('Args:\n    a: Own.', undefined, { guides: [], official: '', inherited: [base] });
  assert.match(inherited, /<summary>Parameters from where<\/summary>[^]*data-params="b"/);
  assert.doesNotMatch(inherited, /data-params="z"/);
  const official = render('Docstring.', undefined, { guides: [], official: 'Site text.\n\n## Parameters\n\n`a` is first.\n\n```python\n## not a heading\n```\n\n## Returns\n\nIt.' });
  assert.doesNotMatch(official, /Docstring/);
  assert.equal(official.match(/<details/g).length, 2);
  assert.match(official, />Parameters<\/button>.*>Returns<\/button>/);
});

test('guide pages keep safe links, code and formulas, and drop links that lead nowhere', () => {
  const guide = c.names.get('torch:notes/autograd');
  const { html } = formatEntry(guide, [
    '## A <code>B</code> title', '## Other <a data-anchor="own-id"></a>', 'See [this](#a-b-title), [site](https://example.org), [gone](gone.html), <a href="doc:torch:notes/cuda#x">CUDA</a>,',
    '<a href="ref:torch.nn.Linear"><code>Linear</code></a> and <a href="ref:torch.nope">nope</a>.', '![x](local.png)![y](https://example.org/y.png)',
    'Inline \ue000a_1 < b_1\ue001.', '\ue002a &= b \\\\ c &= d\ue003', '```python\nx = "<b>"\n```'
  ].join('\n\n'), c);
  assert.match(html, /<h3 data-anchor="a-b-title">/);
  assert.match(html, /<h3 data-anchor="other">Other <a data-anchor="own-id"><\/a>/);
  assert.match(html, /<a href="#a-b-title">this<\/a>, <a href="https:\/\/example\.org">site<\/a>, gone, <a href="#" data-ref-open="torch:notes\/cuda#x"/);
  assert.match(html, /data-ref-open="torch\.nn\.Linear"[^>]*><code>Linear<\/code><\/a> and nope\./);
  assert.equal(html.match(/<img/g).length, 1);
  assert.equal(html.match(/<math/g).length, 2);
  assert.match(html, /<mtable/);
  assert.doesNotMatch(html, /annotation|<b>|[\ue000-\ue008]/);
});

test('wrapped paragraphs flow, while lists and tables keep their lines', () => {
  const line = 'A sentence that runs on until the usual margin of a docstring';
  const html = formatEntry(c.names.get('torch.nn.Linear'), line + '\nand ends here.\n\n' + line + '\n- item\n\n' + line + '  b\na  b', c).html;
  assert.match(html, /docstring and ends here\./);
  assert.match(html, /docstring\n- item/);
  assert.match(html, /docstring  b\na  b/);
});

test('docstrings link the symbols they name and draw their formulas', () => {
  const e = c.names.get('torch.nn.Linear');
  const html = formatEntry(e, 'Intro.\n\nUses :func:`torch.nn.functional.linear`, :class:`~torch.nn.Bilinear`, `ReLU` and `input`; ' +
    'see `the paper <https://example.org/p>`_ and :math:`y = xA^T`.\n\n.. math::\n    a = \\frac{1}{2}\n\n    b = 2\n\nAfter.', c).html;
  for (const name of ['torch.nn.functional.linear', 'torch.nn.Bilinear', 'torch.nn.ReLU'])
    assert.ok(html.includes('data-ref-open="' + name + '"'), name);
  assert.match(html, /<code>input<\/code>/);
  assert.match(html, /<code>Bilinear<\/code>|<code>torch\.nn\.Bilinear<\/code>/);
  assert.match(html, /<a href="https:\/\/example\.org\/p">the paper<\/a>/);
  // The summary of nn.Linear has a formula of its own.
  assert.equal(html.match(/<math/g).length, 4);
  assert.match(html, /After\./);
});
