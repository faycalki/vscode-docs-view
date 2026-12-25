'use strict';
const test = require('node:test'),
  assert = require('node:assert/strict'),
  path = require('node:path');
const { Catalog } = require('../reference/catalog');
const {
  resolve,
  fromDefinition,
  analyze,
  keywordCall,
  cellStart
} = require('../reference/python-symbols');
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
test('definition fallback only accepts unambiguous installed symbols', () => {
  assert.equal(
    fromDefinition('/p/site-packages/numpy/_core/multiarray.py', 'where', c)?.name,
    'numpy.where'
  );
  assert.equal(fromDefinition('/project/numpy/multiarray.py', 'where', c), null);
  assert.equal(fromDefinition('/p/site-packages/sklearn/base.py', 'fit', c), null);
});
test('offline search, signatures, bodies and environment-independent counts', async () => {
  assert.equal(c.packs.reduce((sum, pack) => sum + pack.count, 0), 96226);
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
    ['import pytorch_lightning as pl\npl.Trai|ner()', 'lightning.Trainer'],
    ['from transformers import AutoTokenizer\nt = AutoTokenizer.from_pretrained("x")\nt.apply_chat_temp|late(m)',
      'transformers.PreTrainedTokenizerBase.apply_chat_template'],
    ['from transformers import AutoModelForCausalLM as A\nm = A.from_pretrained("x")\nm.gener|ate()',
      'transformers.GenerationMixin.generate']
  ]) assert.equal(at(code), name, code);
  assert.equal(
    fromDefinition('/p/site-packages/transformers/models/bert/modeling_bert.py', 'BertModel', c)?.name,
    'transformers.BertModel'
  );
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
    const dot = e.topic ? -1 : e.name.lastIndexOf('.');
    if (dot > 0) assert.ok(c.names.has(e.name.slice(0, dot)), e.name);
  }
});

test('Hugging Face argument lists keep their names, types and trailing notes', () => {
  const e = { ...c.names.get('torch.nn.Linear'), sig: 'f(model, sizes)' };
  const html = formatEntry(e, 'Intro.\n\nArgs:\n    model ([`Module`] or `str`, *optional*):\n        The model.\n\n        <Tip>\n\n        A tip.\n\n        </Tip>\n' +
    '    sizes (`tuple`, *optional*, defaults to `(1, 2)`): The sizes.\n\nImportant: keep this.', c).html;
  assert.match(html, /data-params="model"><dt><strong>model<\/strong><span class="ref-type"><code>Module<\/code> or/);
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
