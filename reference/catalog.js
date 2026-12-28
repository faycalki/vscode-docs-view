'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');
const {promisify} = require('node:util');
const gunzip = promisify(require('node:zlib').gunzip);

const ALIAS = new Map(Object.entries({
  np: 'numpy', pd: 'pandas', df: 'pandas.dataframe', s: 'pandas.series', ser: 'pandas.series',
  arr: 'numpy.ndarray', ndarray: 'numpy.ndarray', rng: 'numpy.random.generator',
  sns: 'seaborn', so: 'seaborn.objects', plt: 'matplotlib.pyplot', mpl: 'matplotlib',
  ax: 'matplotlib.axes.axes', fig: 'matplotlib.figure.figure', sp: 'scipy', stats: 'scipy.stats',
  nn: 'torch.nn', f: 'torch.nn.functional', tensor: 'torch.tensor', optim: 'torch.optim',
  tf: 'tensorflow', jnp: 'jax.numpy', nnx: 'flax.nnx', xgb: 'xgboost', lgb: 'lightgbm', cb: 'catboost',
  sm: 'statsmodels.api', smf: 'statsmodels.formula.api', ort: 'onnxruntime', hf: 'transformers',
  opencv: 'cv2', pillow: 'pil', pl: 'lightning.pytorch', 'scikit-image': 'skimage',
  'imbalanced-learn': 'imblearn', huggingface: 'transformers',
  display: 'sklearn.metrics.confusionmatrixdisplay', 'scikit-learn': 'sklearn',
  pytorch: 'torch', py: 'python'
}));
const START = [
  'numpy.reshape', 'pandas.DataFrame.groupby', 'sklearn.model_selection.cross_val_score',
  'seaborn.heatmap', 'scipy.stats.ttest_ind', 'matplotlib.pyplot.subplots',
  'Python: list comprehension', 'torch.nn.Linear', 'torch.nn.functional', 'transformers.pipeline',
  'keras.layers.Dense', 'jax.numpy', 'torch_tutorials:', 'transformers:'
];
// Older import paths that the current packages document under another name.
const MOVED = [['tensorflow.keras', 'keras'], ['pytorch_lightning', 'lightning.pytorch'], ['tf_keras', 'keras']];
// What the transformers Auto classes hand back is a concrete model, tokenizer or configuration.
const AUTO = [
  [/^transformers\.AutoModel\w*$/, ['transformers.PreTrainedModel', 'transformers.GenerationMixin']],
  [/^transformers\.AutoTokenizer$/, ['transformers.PreTrainedTokenizerBase']],
  [/^transformers\.AutoProcessor$/, ['transformers.ProcessorMixin']],
  [/^transformers\.AutoConfig$/, ['transformers.PreTrainedConfig', 'transformers.PretrainedConfig']]
];
const POPULAR = new Set([...START, 'numpy.array', 'numpy.where', 'pandas.read_csv',
  'pandas.DataFrame', 'pandas.Series', 'numpy.ndarray', 'sklearn.metrics.f1_score',
  'sklearn.model_selection.StratifiedKFold', 'sklearn.metrics.ConfusionMatrixDisplay.plot',
  'sklearn.model_selection.train_test_split', 'scipy.stats.norm', 'torch.tensor',
  'torch.Tensor', 'torch.nn.Module', 'torch.nn.functional.relu', 'torch.nn.functional.cross_entropy',
  'torch.nn.Conv2d', 'torch.optim.Adam', 'torch.optim.AdamW', 'torch.utils.data.DataLoader',
  'torch.utils.data.Dataset', 'torch.no_grad', 'torch.einsum', 'transformers.Trainer',
  'transformers.AutoModel', 'transformers.AutoTokenizer',
  'transformers.PreTrainedModel.from_pretrained', 'datasets.load_dataset', 'keras.Model',
  'keras.Sequential', 'tensorflow.constant', 'tensorflow.data.Dataset', 'jax.jit', 'jax.grad',
  'xgboost.XGBClassifier', 'lightgbm.LGBMClassifier', 'cv2.imread', 'optuna.create_study',
  'builtins.range', 'builtins.enumerate', 'builtins.zip']);
// The first page of the documentation, for projects whose list of pages has no text of its own.
const HOMES = {sentence_transformers: 'sentence_transformers:quickstart', keras: 'keras:Getting started', flax: 'flax:NNX',
  lightning: 'lightning:PyTorch Lightning', 'lightning.pytorch': 'lightning:PyTorch Lightning', spacy: 'spacy:usage',
  'flax.nnx': 'flax:NNX', 'flax.linen': 'flax:Linen', einops: 'einops:1-einops-basics', catboost: 'catboost:concepts/python-quickstart'};
// These constants have no text of their own. The page about tensor attributes has the table of all types.
const DTYPES = /^torch\.(?:bfloat16|float(?:16|32|64)?|half|double|u?int(?:8|16|32|64)|short|int|long|bool|complex(?:32|64|128)|cfloat|cdouble)$/;
const REFERRAL = /^(?:[^\n]{0,40}\b)?(?:[Ss]ee|[Rr]efer to|[Aa]lias (?:of|for)|(?:[Ii]n|[Oo]ut-of)-place version of|[Ee]quivalent to)\s+(?:the )?(?:documentation (?:of|for|in) )?(?::[\w:]+:)?`+~?\.?([\w.]+)(?:\(\))?`/m;
const BASES = {
  python: 'https://docs.python.org/3/search.html', numpy: 'https://numpy.org/doc/stable/search.html',
  pandas: 'https://pandas.pydata.org/docs/search.html', scipy: 'https://docs.scipy.org/doc/scipy/reference/search.html',
  sklearn: 'https://scikit-learn.org/stable/search.html', seaborn: 'https://seaborn.pydata.org/search.html',
  matplotlib: 'https://matplotlib.org/stable/search.html', torch: 'https://docs.pytorch.org/docs/stable/search.html'
};

// Guides are named by library and path, as in torch:notes/autograd. The library alone is its list of guides.
const guideParent = name => {
  const [library, page] = name.split(/:(.*)/s);
  return page ? library + ':' + page.slice(0, Math.max(0, page.lastIndexOf('/'))) : null;
};
const guideTitle = name => {
  const words = name.slice(name.search(/[^:/]*$/)).replace(/[_-]+/g, ' ');
  return words && words[0].toUpperCase() + words.slice(1);
};

const squeeze = s => s.replace(/[^a-z0-9]+/g, '');
const words = s => s.replace(/([a-z\d])([A-Z])/g, '$1 $2').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
function seedAt(line, column) {
  for (const item of line.matchAll(/[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*/g)) {
    if (item.index <= column && column <= item.index + item[0].length) return item[0];
  }
  return '';
}

function queryParts(input, packs) {
  const raw = String(input || '').trim().slice(0, 180);
  const text = raw.toLowerCase()
    .replace(/^(df|s|ser)\.groupby(?:\([^)]*\))?\./, (_, receiver) =>
      receiver === 'df' ? 'pandas.api.typing.dataframegroupby.' : 'pandas.api.typing.seriesgroupby.')
    .replace(/^([a-z_]\w*(?:\.[a-z_]\w*)*)\s*[\[(].*$/, '$1');
  const [head, ...rest] = text.split('.');
  const qualified = rest.length > 0;
  const translated = ALIAS.get(head);
  const full = qualified ? [translated || head, ...rest].join('.') : text;
  const pack = (translated || head).split('.')[0];
  const scoped = qualified ? packs.get(pack) ?? null : null;
  return {raw, text, full, qualified, scoped, tokens: words(text).split(' ').filter(Boolean),
    compact: squeeze(text), suffix: rest.join('.'), head};
}

function subsequence(needle, haystack) {
  if (needle.length < 3 || needle.length > haystack.length) return 0;
  let last = -1, first = -1;
  for (const c of needle) {
    last = haystack.indexOf(c, last + 1);
    if (last < 0) return 0;
    if (first < 0) first = last;
  }
  const spread = last - first + 1 - needle.length;
  return spread <= Math.max(4, needle.length) ? 230 - spread * 3 - first : 0;
}

// Equally good matches favor the libraries that most code starts from.
const WEIGHT = {python: 4, numpy: 4, pandas: 4, sklearn: 4, scipy: 4, matplotlib: 4, seaborn: 4, torch: 4,
  transformers: 2, tensorflow: 2, keras: 2, jax: 2};

// The library reference of Python also covers modules that few programs use, such as ast and msilib.
const COMMON = /^(?:Python: |(?:builtins|argparse|asyncio|collections|contextlib|copy|csv|dataclasses|datetime|enum|functools|glob|itertools|json|logging|math|os|pathlib|pickle|random|re|shutil|statistics|string|subprocess|sys|tempfile|threading|time|typing|urllib)(?:\.|$))/;

class Entry {
  constructor(row, pack) {
    const [name, sig, summary, doc, tags, link, kind, bases] = row;
    this.name = name;
    this.sig = sig;
    this.summary = summary;
    this.doc = doc;
    this.kind = kind;
    this.bases = bases;
    this.tags = (tags || '').toLowerCase();
    this.link = link;
    this.pack = pack;
    this.topic = name.startsWith('Python: ');
    this.guide = pack.kind === 'guides';
    if (this.guide) {
      this.title = sig || guideTitle(name) || pack.label + ' guides';
      this.sig = '';
    }
    this.key = this.topic ? name.slice(8).toLowerCase() : this.guide ? this.title.toLowerCase() : name.toLowerCase()
      .replace(/^pandas\.core\.groupby\.generic\.(dataframegroupby|seriesgroupby)\./, 'pandas.api.typing.$1.');
    this.leaf = this.topic || this.guide ? this.key : this.key.slice(this.key.lastIndexOf('.') + 1);
    this.priority = (POPULAR.has(name) ? 20 : 0) + (this.key.startsWith('builtins.') ? 7 : 0)
      + (pack.id === 'python' && !COMMON.test(name) ? 0 : WEIGHT[pack.library || pack.id] || 0) - Math.min(6, this.key.split('.').length)
      - (name.startsWith('tensorflow.raw_ops.') ? 60 : 0); // The same operations under friendlier names come first.
  }
  // Only searches need these, and cursor lookups should not wait for them.
  get cleanName() { return this.keep('cleanName', words(this.topic ? this.name.slice(8) : this.name)); }
  get cleanTitle() { return this.keep('cleanTitle', words(this.title)); }
  get compactLeaf() { return this.keep('compactLeaf', squeeze(this.leaf)); }
  get compactName() { return this.keep('compactName', squeeze(this.key)); }
  get extra() { return this.keep('extra', (this.summary + ' ' + this.sig).toLowerCase()); }
  keep(field, value) {
    Object.defineProperty(this, field, {value});
    return value;
  }
}

// Guides answer questions in words. A symbol with the same name comes first.
function scoreGuide(e, q) {
  if (e.name === q.raw) return 1050;
  if (e.key === q.text) return 900;
  if (q.qualified && !/\s/.test(q.text) || !q.tokens.length) return 0;
  const title = ' ' + e.cleanTitle;
  // "fine-tune" should find "fine-tuning".
  const terms = q.tokens.filter(t => t !== e.pack.library.toLowerCase()).map(t => t.length > 3 ? t.replace(/(?:ing|ers?|es|ed|e|s)$/, '') : t);
  if (terms.length && terms.every(t => title.includes(' ' + t))) {
    return (terms.length > 1 ? 780 : 640) - Math.min(100, title.length);
  }
  if (terms.length < 2) return 0;
  const found = terms.filter(t => title.includes(' ' + t) || e.extra.includes(t)).length;
  return found === terms.length ? 290 : found > 1 && found === terms.length - 1 ? 200 : 0;
}

function score(e, q) {
  if (e.guide) return scoreGuide(e, q);
  if (q.scoped && e.pack.id !== q.scoped) return 0;
  if (e.name === q.raw) return 1050;
  if (e.key === q.full || e.leaf === q.text) return 1000;
  if (!q.qualified && ALIAS.has(q.text)) {
    const prefix = ALIAS.get(q.text);
    if (e.key === prefix) return 995;
    if (e.key.startsWith(prefix + '.')) return 740 - Math.min(80, e.key.length - prefix.length);
  }
  if (q.qualified) {
    if (e.key.endsWith('.' + q.full)) return 960;
    if (e.key.startsWith(q.full)) return 855 - Math.min(100, e.key.length - q.full.length);
    if (e.key.includes('.' + q.full)) return 790;
    // Allow library + short symbol even if the package normally exports it in a submodule.
    if (q.scoped && q.head !== 'df' && q.suffix && !q.suffix.includes('.') && e.leaf === q.suffix) return 730;
    if (q.scoped && q.suffix && e.leaf.startsWith(q.suffix) && q.full.split('.').length === 2) return 630;
    return 0;
  }
  if (/[^a-z0-9\s]/.test(q.text) && e.topic && e.tags.split(' ').includes(q.text)) return 955;
  if (!q.compact) return 0;
  if (e.compactLeaf === q.compact) return 965;
  if (e.tags && e.tags === q.text) return 925;
  if (e.leaf.startsWith(q.text)) return 870 - Math.min(90, e.leaf.length - q.text.length);
  if (e.compactLeaf.startsWith(q.compact)) return 840 - Math.min(90, e.compactLeaf.length - q.compact.length);
  if (e.tags && (' ' + e.tags + ' ').includes(' ' + q.text + ' ')) return 815;
  if (e.compactLeaf.includes(q.compact)) return 730;
  if (e.compactName.includes(q.compact)) return 655;
  if (q.tokens.length > 1 && q.tokens.every(t => e.cleanName.includes(t) || e.tags.includes(t))) return 600;
  if (q.text.length > 2 && e.extra.includes(q.text)) return 330;
  if (q.tokens.length > 1 && q.tokens.every(t => e.cleanName.includes(t) || e.tags.includes(t) || e.extra.includes(t))) return 300;
  return subsequence(q.compact, e.compactLeaf);
}

async function unzipJSON(file) {
  return JSON.parse((await gunzip(await fs.readFile(file))).toString('utf8'));
}

async function readPacks(root, local = false) {
  const data = JSON.parse(await fs.readFile(path.join(root, 'catalog.json'), 'utf8'));
  if (data.schema !== 1 || !Array.isArray(data.packs)) throw new Error('Unsupported reference catalog.');
  return data.packs.filter(p => /^[A-Za-z]\w*$/.test(p.id)).map(p => ({...p, root, local}));
}

class Catalog {
  constructor(packs, entries, aliases = []) {
    this.packs = packs;
    this.entries = entries.flat();
    this.names = new Map(this.entries.map(entry => [entry.name, entry]));
    this.aliases = new Map(aliases.flatMap(Object.entries));
    this.scopes = new Map(packs.map(p => [p.id.toLowerCase(), p.id]));
    this.chunks = new Map();
    this.children = new Map();
    this.links = new Map();
    this.connect();
  }
  // Give every dotted prefix a page that lists what it contains, documented or not.
  connect() {
    for (let i = 0; i < this.entries.length; i++) {
      const e = this.entries[i];
      let parent = e.guide ? guideParent(e.name) : e.topic ? null : e.name.slice(0, Math.max(0, e.name.lastIndexOf('.')));
      if (!parent) continue;
      // A class can have a few members listed under another path to it. That path still leads to the class.
      if (!this.names.has(parent) && this.names.has(this.aliases.get(parent))) parent = this.aliases.get(parent);
      if (!this.names.has(parent)) {
        const kind = e.guide ? 'guide' : /^[A-Z]/.test(parent.slice(parent.lastIndexOf('.') + 1)) ? 'class' : 'module';
        const added = new Entry([parent, '', '', -1, '', null, kind], e.pack);
        this.names.set(parent, added);
        this.entries.push(added); // Visited later by this loop, so its own parent is linked too.
      }
      if (!this.children.has(parent)) this.children.set(parent, []);
      this.children.get(parent).push(e);
    }
  }
  // Follow re-exports, moved packages and base classes to the entry that documents a dotted name.
  find(name, depth = 0) {
    const exact = this.names.get(name);
    if (exact || depth > 8) return exact;
    if (DTYPES.test(name)) return this.names.get('torch:tensor_attributes');
    if (this.aliases.has(name)) return this.find(this.aliases.get(name), depth + 1);
    for (const [from, to] of MOVED) {
      if (name === from || name.startsWith(from + '.')) return this.find(to + name.slice(from.length), depth + 1);
    }
    const dot = name.lastIndexOf('.');
    const owner = dot > 0 ? this.find(name.slice(0, dot), depth + 1) : undefined;
    return owner && this.member(owner, name.slice(dot + 1), depth + 1);
  }
  member(owner, leaf, depth = 0) {
    const own = this.names.get(owner.name + '.' + leaf) ||
      (this.aliases.has(owner.name + '.' + leaf) && this.find(owner.name + '.' + leaf, depth + 1));
    if (own) return own;
    for (const base of this.basesOf(owner)) {
      const inherited = this.names.get(base.name + '.' + leaf);
      if (inherited) return inherited;
    }
    return undefined;
  }
  basesOf(e) {
    const listed = e.bases || AUTO.find(([pattern]) => pattern.test(e.name))?.[1] || [];
    return [...new Set(listed.map(name => this.names.get(name) || this.names.get(this.aliases.get(name))))]
      .filter(base => base && base !== e);
  }
  parentOf(e) {
    if (e.guide) return guideParent(e.name) ?? (this.names.has(e.pack.library) ? e.pack.library : undefined);
    return e.topic ? undefined : e.name.slice(0, Math.max(0, e.name.lastIndexOf('.'))) || undefined;
  }
  // The guide collections that belong to the library of an entry, such as the PyTorch docs and tutorials.
  guidePacks(e) {
    const library = e.pack.library || e.name.split('.', 1)[0];
    return e.topic ? [] : this.packs.filter(p => p.kind === 'guides' && (p.library === library || p.library === e.pack.id));
  }
  ancestorsOf(e) {
    const bases = new Set();
    for (let next = this.basesOf(e); next.length && bases.size < 12; next = next.flatMap(b => this.basesOf(b))) {
      for (const base of next) if (base !== e) bases.add(base);
    }
    return [...bases];
  }
  inheritedNames(e) {
    const owner = this.names.get(this.parentOf(e));
    return owner?.kind === 'class' ? this.ancestorsOf(owner).map(b => b.name + '.' + e.leaf) : [];
  }
  // Hand-written API text and the guides that explain a symbol, from the project's own documentation.
  async related(name, follow = true) {
    const e = this.names.get(name);
    const found = {official: '', guides: [], inherited: [], published: false};
    if (!e || e.guide) return found;
    // The websites of these libraries are made from their docstrings.
    found.published = /^(?:numpy|pandas|scipy|sklearn|matplotlib|seaborn)$/.test(e.pack.id);
    for (const pack of this.guidePacks(e)) {
      if (!this.links.has(pack.id)) {
        this.links.set(pack.id, unzipJSON(path.join(pack.root, pack.id + '.links.gz'))
          .catch(err => { this.links.delete(pack.id); throw err; }));
      }
      const {mentions, details, published = [], calls = {}} = await this.links.get(pack.id);
      pack.published ||= new Set(published);
      // A website that documents a class or module also shows its members.
      found.published ||= pack.published.has('*') || pack.published.has(name) || pack.published.has(this.parentOf(e));
      // Websites describe an inherited member once, under the class that defines it.
      const source = [name, ...this.inheritedNames(e)].find(n => Object.hasOwn(details, n));
      if (source) {
        found.official ||= await this.text(pack, details[source]);
        found.calls ||= calls[source];
      }
      const pages = this.pages(pack);
      if (Object.hasOwn(mentions, name)) found.guides.push(...mentions[name].map(n => pages.get(n)).filter(Boolean));
    }
    // The page about a module usually carries its name.
    const place = name.replace('.', ':');
    let same = [e.pack.id + ':' + name, place, place.replace(/\./g, '/'), e.kind === 'module' && place.replace(':', ':API/').replace(/\./g, '/')]
      .map(n => this.names.get(n)).find(g => g?.guide);
    same ||= e.kind === 'module' && this.guidePacks(e).flatMap(p => [...this.pages(p).values()])
      .find(g => g.title === name || (g.title.startsWith(name + ' ') && /\bmodule\b/.test(g.title)));
    if (same) found.guides = [same, ...found.guides.filter(g => g !== same)];
    // A module's own page on the website replaces its docstring.
    const home = e.kind === 'module' && (same || (name === e.pack.id && [HOMES[name], name + ':'].map(n => this.names.get(n)).find(g => g?.doc >= 0)));
    if (home && home.doc >= 0 && !found.official) {
      found.official = await this.body(home.name);
      found.home = home;
    }
    const referred = !found.official && follow && await this.referred(e);
    if (referred) found.referred = referred;
    // Subclasses often leave the arguments of their base class out.
    if (e.kind === 'class') {
      found.inherited = await Promise.all(this.ancestorsOf(e).map(async base => ({entry: base, body: await this.body(base.name)})));
    }
    return found;
  }
  // The text of torch.Tensor.add_ says only that it is the in-place version of Tensor.add, which says to see torch.add.
  async referred(e) {
    let from = e;
    for (let hops = 0; hops < 4; hops++) {
      const text = (await this.body(from.name)).replace(/^\w[\w.]*\([^\n]*\n+/, '').trim();
      const target = text.length < 400 && REFERRAL.exec(text)?.[1].replace(/\.$/, '');
      if (!target) break;
      const library = from.name.split('.', 1)[0], owner = this.parentOf(from);
      const next = [target, library + '.' + target, owner + '.' + target].map(n => this.find(n)).find(n => n && n !== from && n !== e && !n.guide && n.kind !== 'module');
      if (!next) break;
      from = next;
    }
    if (from === e) return undefined;
    const { official, calls } = await this.related(from.name, false);
    return {entry: from, body: await this.body(from.name), official, calls};
  }
  pages(pack) {
    pack.pages ||= new Map(this.entries.filter(e => e.pack === pack && e.doc >= 0).map(e => [e.doc, e]));
    return pack.pages;
  }
  static async load(bundled, overlay) {
    const packs = new Map((await readPacks(bundled)).map(p => [p.id, p]));
    if (overlay) for (const p of await readPacks(overlay, true)) packs.set(p.id, {...p, base: packs.get(p.id)});
    const selected = [...packs.values()];
    const entries = await Promise.all(selected.map(async p => {
      const rows = await unzipJSON(path.join(p.root, p.id + '.index.gz'));
      if (p.local && rows.some(row => !row[6])) {
        // Indexes created by 0.2 lack symbol kinds. Reuse metadata for exact public names.
        const bundledRows = await unzipJSON(path.join(bundled, p.id + '.index.gz'));
        const kinds = new Map(bundledRows.map(row => [row[0], row[6]]));
        for (const row of rows) row[6] ||= kinds.get(row[0]) || 'symbol';
      }
      if (rows.length !== p.count) throw new Error('Incomplete index for ' + p.label + '.');
      const found = rows.map(row => new Entry(row, p));
      if (p.local && p.id === 'python' && p.base) {
        // An index of your interpreter covers fewer modules than docs.python.org does.
        const names = new Set(rows.map(row => row[0]));
        for (const row of await unzipJSON(path.join(p.base.root, p.id + '.index.gz'))) if (!names.has(row[0])) found.push(new Entry(row, p.base));
      }
      return found;
    }));
    const aliases = await Promise.all(selected.filter(p => p.aliases)
      .map(p => unzipJSON(path.join(p.root, p.id + '.alias.gz'))));
    return new Catalog(selected, entries, aliases);
  }
  search(input, group = '', recent = [], limit = 45) {
    const q = queryParts(input, this.scopes);
    if (!q.text) {
      const choices = [...new Set([...recent, ...START])].map(n => this.names.get(n))
        .filter(e => e && (!group || e.pack.id === group));
      if (group && choices.length < 5) {
        const seen = new Set(choices);
        for (const e of this.entries) {
          if (e.pack.id === group && !seen.has(e)) choices.push(e);
          if (choices.length >= 12) break;
        }
      }
      return {total: choices.length, entries: choices.slice(0, limit)};
    }
    const candidates = [];
    for (const e of this.entries) {
      if (group && e.pack.id !== group) continue;
      const value = score(e, q);
      if (value) candidates.push([value + e.priority, e]);
    }
    const reached = q.qualified && this.reached(q, !candidates.length);
    if (reached && !(group && reached.pack.id !== group)) {
      const listed = candidates.find(pair => pair[1] === reached);
      if (listed) listed[0] = Math.max(listed[0], 1040);
      else candidates.push([1040, reached]);
    }
    candidates.sort((a, b) => b[0] - a[0] || a[1].key.length - b[1].key.length || a[1].name.localeCompare(b[1].name));
    return {total: candidates.length, entries: candidates.slice(0, limit).map(pair => pair[1])};
  }
  // Searches such as nn.Linear.state_dict or a full defining path name a symbol indirectly.
  reached(q, loose) {
    const path = q.raw.replace(/\s*[[(].*$/, '');
    const head = path.split('.', 1)[0];
    const exact = this.find((ALIAS.get(head.toLowerCase()) || head) + path.slice(head.length)) || this.find(path);
    if (exact) return exact;
    if (!this.owners) {
      this.owners = new Map();
      for (const e of this.entries) {
        if (!this.owners.has(e.key) || e.kind === 'class') this.owners.set(e.key, e);
      }
    }
    const key = q.full.slice(0, q.full.lastIndexOf('.'));
    const leaf = path.slice(path.lastIndexOf('.') + 1);
    const owner = this.owners.get(key);
    if (owner || !loose || key.includes('.')) return owner && this.member(owner, leaf);
    return this.entries.filter(e => e.kind === 'class' && e.leaf === key)
      .sort((a, b) => b.priority - a.priority).map(e => this.member(e, leaf)).find(Boolean);
  }
  publicEntry(e) {
    return {name: e.name, sig: e.sig, summary: e.summary, label: e.pack.label, version: e.pack.version,
      origin: e.pack.local ? 'Your interpreter' : e.pack.kind === 'starter' ? 'Starter cards' : 'Bundled'};
  }
  async body(name) {
    const e = this.names.get(name);
    if (!e || e.doc < 0) return '';
    return this.text(e.pack, e.doc);
  }
  async text({id, root, chunk}, number) {
    const key = id + '.doc.' + Math.floor(number / chunk) + '.gz';
    if (!this.chunks.has(key)) {
      if (this.chunks.size >= 16) this.chunks.delete(this.chunks.keys().next().value);
      this.chunks.set(key, unzipJSON(path.join(root, key)).catch(err => { this.chunks.delete(key); throw err; }));
    }
    return (await this.chunks.get(key))[number % chunk];
  }
  official(name) {
    const e = this.names.get(name);
    if (!e) return null;
    // Only these hand-checked starter links are direct URLs. Other entries search the project site.
    if (e.link && e.pack.kind === 'starter' && e.link.startsWith('https://docs.pytorch.org/docs/2.9/generated/')) return e.link;
    let base = BASES[e.pack.id];
    if (!base) return null;
    if (e.pack.id === 'python') base = base.replace('/3/', '/' + e.pack.version.split('.').slice(0, 2).join('.') + '/');
    const q = e.topic ? e.leaf : e.name.replace(/^builtins\./, '');
    return base + '?q=' + encodeURIComponent(q);
  }
}

module.exports = {Catalog, readPacks, seedAt};
