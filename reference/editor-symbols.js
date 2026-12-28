'use strict';

// Ask the editor's own Python support what a name means, then find the page that documents it.
// Its answers are places in library source, type stubs or the standard library, and they often
// name a private module or base class, or one place for each overload.

const { analyze, resolve } = require('./python-symbols');

const INSTALLED = /(?:^|\/)(?:site-packages|dist-packages)\/(?!.*\/(?:site|dist)-packages\/)(.+)\.pyi?$/;
const STUBS = /(?:^|\/)(?:typeshed[\w-]*\/stubs\/[^/]+|(?:bundled|typings)\/(?:[\w-]+\/)*?(?:partial-)?stubs|typeshed[\w-]*\/stdlib)\/(.+)\.pyi?$/;
const STANDARD = /(?:^|\/)(?:python3(?:\.\d+)?|Lib)\/(.+)\.pyi?$/;
// The types that most values have, for libraries whose results the editor cannot follow.
const COMMON = ['pandas.DataFrame', 'pandas.Series', 'numpy.ndarray', 'torch.Tensor', 'torch.nn.Module',
  'matplotlib.axes.Axes', 'matplotlib.figure.Figure', 'tensorflow.Tensor', 'tensorflow.data.Dataset', 'keras.Model',
  'jax.Array', 'datasets.Dataset', 'spacy.tokens.Doc', 'spacy.tokens.Token', 'spacy.tokens.Span',
  'transformers.PreTrainedModel', 'transformers.PreTrainedTokenizerBase',
  'transformers.BatchEncoding', 'PIL.Image.Image',
  'seaborn.FacetGrid', 'optuna.Study', 'optuna.Trial'];

function moduleOf(path) {
  const file = path.replace(/\\/g, '/');
  const installed = INSTALLED.exec(file);
  const m = installed || STUBS.exec(file) || STANDARD.exec(file);
  if (!m) return null;
  const parts = m[1].split('/');
  // The standard library implements io in _io.
  if (!installed) parts[0] = parts[0].replace(/^_(?=[a-z])/, '').replace(/^collections_abc$/, 'collections.abc');
  parts[0] = parts[0].replace(/-stubs$/, '');
  if (parts[parts.length - 1] === '__init__') parts.pop();
  return parts.every((part) => /^[\w.]+$/.test(part)) ? parts.join('.') : null;
}

// The definition on a row of a source file and the classes around it.
function declaredAt(lines, row) {
  const own = /^(\s*)(?:async\s+)?(def|class)\s+(\w+)/.exec(lines[row] || '');
  const classes = [];
  let indent = (lines[row] || '').search(/\S/);
  for (let n = row - 1; n >= 0 && indent > 0; n--) {
    const m = /^(\s*)(?:(?:async\s+)?def|(class)\s+(\w+)|if|else|try|except|with|for|while)\b/.exec(lines[n]);
    if (!m || m[1].length >= indent) continue;
    indent = m[1].length;
    if (m[2]) classes.unshift(m[3]);
  }
  return { kind: own?.[2], name: own?.[3], classes };
}

function shared(a, b) {
  // jax._src.lax.lax holds the code of jax.lax.
  const [left, right] = [a.split('.').filter((part) => !/^(?:_\w+|src)$/.test(part)), b.split('.')];
  let n = 0;
  while (n < left.length && left[n] === right[n]) n++;
  return n;
}

const packOf = (module, catalog) => {
  const top = module.split('.')[0];
  if (catalog.packs.some((pack) => pack.id === top)) return top;
  // Only the standard library is documented under names that differ from its pack.
  return catalog.names.get(top)?.pack.id || null;
};

function classEntry(module, classes, catalog) {
  const path = classes.join('.');
  const exact = catalog.find(module + '.' + path);
  if (exact) return exact;
  const pack = packOf(module, catalog);
  return nearest(module, pack ? named(catalog, path).filter((e) => e.pack.id === pack && e.kind === 'class') : []);
}

// Implementation modules are close to the public module that exports them.
function nearest(module, entries, owner = '') {
  const alike = (e) => {
    const other = e.name.split('.').slice(-2)[0];
    let n = 0;
    while (n < owner.length && owner[n] === other[n]) n++;
    return n;
  };
  return entries
    .map((e) => [shared(module, e.name), e, alike(e)])
    .sort((a, b) => b[0] - a[0] || b[2] - a[2] || b[1].priority - a[1].priority || a[1].name.length - b[1].name.length)[0]?.[1];
}

// Every symbol by the last part of its name.
const leaves = new WeakMap();
function named(catalog, path) {
  if (!leaves.has(catalog)) {
    const index = new Map();
    for (const e of catalog.entries) {
      if (e.guide || e.topic) continue;
      const leaf = e.name.slice(e.name.lastIndexOf('.') + 1);
      if (index.has(leaf)) index.get(leaf).push(e);
      else index.set(leaf, [e]);
    }
    leaves.set(catalog, index);
  }
  const found = leaves.get(catalog).get(path.slice(path.lastIndexOf('.') + 1)) || [];
  return path.includes('.') ? found.filter((e) => e.name.endsWith('.' + path)) : found;
}

const plain = (text) => text.replace(/:[\w:]+:(?=`)/g, '').replace(/&\w+;/g, ' ').replace(/[^\w]+/g, ' ').trim().toLowerCase();

/** Find the page for a definition that is `name` within `classes` of a module. */
function fromPlace({ module, classes, name, kind }, { catalog, receivers = [], description = '' }) {
  if (kind !== 'class') {
    // The object in front of the dot says more than the base class that holds the code.
    const pack = packOf(module, catalog);
    for (const receiver of receivers) {
      const member = receiver.pack.id === pack && classes.length && catalog.member(receiver, name);
      if (member) return member;
    }
  }
  if (!classes.length) {
    const direct = catalog.find(module + '.' + name);
    if (direct) return direct;
    if (module === 'torch._C._VariableFunctions') return catalog.find('torch.' + name) || null;
  } else {
    // torch._C.TensorBase holds most of what torch.Tensor can do.
    const owner = classEntry(module, classes, catalog) ||
      (kind !== 'class' && classEntry(module, [classes[classes.length - 1].replace(/^_+|_*(?:Base|Mixin)$/g, '')], catalog));
    if (owner && kind !== 'class') {
      const member = catalog.member(owner, name);
      // A constructor is documented with its class.
      if (member || /^__(?:init|new|call)__$/.test(name)) return member || owner;
    } else if (owner && classes[classes.length - 1] === name) return owner;
  }
  const pack = packOf(module, catalog);
  if (!pack) return null;
  // Private implementation modules and base classes hold the code of several public names.
  const inClass = classes.length > 0 && kind !== 'class';
  const candidates = named(catalog, name).filter(
    (e) => e.pack.id === pack && (catalog.names.get(catalog.parentOf(e))?.kind === 'class') === inClass
  );
  const text = plain(description);
  const same = text && candidates.filter((e) => e.summary && text.startsWith(plain(e.summary).slice(0, 60)));
  if (same.length) return nearest(module, same, classes[classes.length - 1]);
  if (!inClass) {
    // numpy._core.multiarray.where is numpy.where, although numpy.ma has a function of that name too.
    const top = /\._/.test(module) && candidates.find((e) => e.name === pack + '.' + name);
    if (candidates.length < 2 || top) return top || candidates[0] || null;
    const [first, second] = candidates.map((e) => [shared(module, e.name), e]).sort((a, b) => b[0] - a[0]);
    return first[0] > 1 && first[0] > second[0] ? first[1] : null;
  }
  // Without a docstring to compare, a method of the same name has to come from the same part of the library.
  const near = !text && nearest(module, candidates, classes[classes.length - 1]);
  return near && shared(module, near.name) > 1 ? near : null;
}

function wordAt(lines, pos) {
  const line = lines[pos.line] || '';
  const words = [...line.matchAll(/[A-Za-z_]\w*/g)];
  return (
    words.find((m) => m.index <= pos.character && pos.character < m.index + m[0].length) ||
    words.find((m) => m.index + m[0].length === pos.character)
  );
}

/** The name in front of the dot, and whether it is called or indexed: df in df.head and df["a"].head. */
function receiverAt(lines, pos) {
  const word = wordAt(lines, pos);
  if (!word) return null;
  let line = pos.line,
    text = lines[line].slice(0, word.index);
  const skip = () => {
    text = text.replace(/[\s\\]+$/, '');
    while (!text && line > 0 && pos.line - line < 100) text = lines[--line].replace(/[\s\\]+$/, '');
  };
  skip();
  if (!text.endsWith('.')) return null;
  text = text.slice(0, -1);
  skip();
  // df[["a", "b"]] and df[mask] keep the type of df, and df["a"] is one of its columns.
  const several = /\[\s*\[[^\]]*\]\s*\]$/.test(text);
  let suffix = '';
  while (/[)\]]$/.test(text)) {
    suffix ||= text.slice(-1) === ')' ? 'call' : 'item';
    let depth = 0;
    for (;;) {
      const c = text.slice(-1);
      if (!c) {
        const before = line;
        skip();
        if (line === before) return { suffix };
        continue;
      }
      if (')]}'.includes(c)) depth++;
      if ('([{'.includes(c)) depth--;
      text = text.slice(0, -1);
      if (!depth) break;
    }
    text = text.trimEnd();
  }
  const name = /[A-Za-z_]\w*$/.exec(text);
  return name ? { position: { line, character: name.index }, name: name[0], suffix, several } : { suffix };
}

// Libraries that the code imports, by the name of their pack.
function importedPacks(documents, catalog) {
  const packs = new Set();
  for (const doc of documents) {
    for (const line of analyze(doc).lines) {
      const m = /^\s*(?:from\s+(\w+)[\w.]*\s+import\b|import\s+(.+))/.exec(line);
      for (const name of m ? (m[1] || m[2]).split(',') : []) {
        const top = name.trim().split(/[.\s]/)[0];
        if (catalog.packs.some((pack) => pack.id === top)) packs.add(top);
      }
    }
  }
  return packs;
}

/**
 * @param editor The editor's language features: `places(kind, position)` gives `{path, line}` for
 * 'definition' or 'type', `hover(position)` gives Markdown, and `read(place)` gives the lines of its file.
 * @returns the entry, with the attribute to look for `within` its page if only the owner has one.
 */
async function fromEditor({ doc, pos, catalog, previous = [], editor }) {
  const { lines } = analyze(doc);
  const word = wordAt(lines, pos);
  if (!word) return null;
  const at = { line: pos.line, character: word.index };
  const receiver = receiverAt(lines, pos);
  const [places, description, owners, returned] = await Promise.all([
    editor.places('definition', at),
    editor.hover(at),
    receiver?.position && receiver.suffix !== 'call' ? editor.places('type', receiver.position) : [],
    receiver?.position && receiver.suffix === 'call' ? editor.hover(receiver.position) : ''
  ]);
  const declared = async (place) => {
    const module = moduleOf(place.path);
    return { ...declaredAt(await editor.read(place), place.line), module };
  };
  const typeOf = async (place) => {
    const found = await declared(place);
    return found.module && found.kind === 'class'
      ? classEntry(found.module, [...found.classes, found.name], catalog)
      : null;
  };
  const found = await Promise.all(places.slice(0, 12).map(declared));
  const library = found.filter((place) => place.module);
  let receivers = (await Promise.all(owners.slice(0, 4).map(typeOf))).filter(Boolean);
  if (receiver?.suffix === 'item') {
    receivers = receivers.filter((e) => /^(?:pandas\.(?:DataFrame|Series)|numpy\.ndarray|torch\.Tensor)$/.test(e.name));
    const column = catalog.names.get('pandas.Series');
    if (column && !receiver.several && receivers[0]?.name === 'pandas.DataFrame') receivers.unshift(column);
  }
  // scipy.stats.expon(1).cdf is described as a method of expon itself.
  const callee = receiver?.suffix === 'call' && receiver.position && resolve(doc, receiver.position, catalog, previous);
  if (callee) receivers.unshift(callee);
  const result = /^```python\s*(?:\(\w+\)\s*)?class\s+(\w+)/.exec(returned)?.[1] || /->\s*\(?([^\n]*)/.exec(returned)?.[1] || '';
  for (const type of result.match(/[A-Za-z_]\w*/g) || []) {
    for (const place of library.slice(0, 1)) {
      const pack = packOf(place.module, catalog);
      const owner = nearest(place.module, named(catalog, type).filter((e) => e.kind === 'class' && e.pack.id === pack));
      if (owner) receivers.push(owner);
    }
  }
  const docstring = description.split(/\n---\n/).slice(1).join('\n').replace(/^\s*(?:\w[\w.]*\([^\n]*\n+)+/, '');
  for (const place of library) {
    const name = place.name || word[0];
    // A name that is assigned rather than defined is an attribute, a constant or a module.
    const entry = (!place.kind && !place.classes.length && place.module.endsWith('.' + name) && catalog.find(place.module)) ||
      fromPlace({ ...place, name, classes: place.kind === 'class' ? [...place.classes, name] : place.classes },
        { catalog, receivers, description: docstring });
    if (entry) return { entry };
  }
  for (const place of library) {
    // Fitted attributes such as best_params_ and constants such as os.environ are part of a longer page.
    const owner = place.classes.length
      ? receivers.find((e) => e.pack.id === packOf(place.module, catalog)) || classEntry(place.module, place.classes, catalog)
      : catalog.find(place.module);
    if (owner) return { entry: owner, parameter: word[0], within: true };
  }
  if (library.length) return null;
  if (found.length) {
    // For a variable of the user's own, show its type. Their own functions and classes keep the editor's text.
    if (found.some((place) => place.name === word[0]) || /^```python\s*\((?:module|function|method|class)\)/.test(description)) return null;
    for (const place of await editor.places('type', at)) {
      const entry = await typeOf(place);
      // A page about int says less than the inferred type of the variable.
      if (entry && !entry.name.startsWith('builtins.')) return { entry };
    }
    return null;
  }
  // The editor could not follow the code, as in axes[0].set_title. Accept a name that has one likely meaning.
  if (!receiver || /\n---\n/.test(description) || /^(?:self|cls)$/.test(receiver.name || '')) return null;
  if (receiver.name && lines.some((line) => /^\s*(?:from|import)\b/.test(line) && new RegExp('\\b' + receiver.name + '\\b').test(line))) return null;
  // A plain Python value can have a method called split or copy as well.
  if (['str', 'list', 'dict', 'set'].some((type) => catalog.names.has('builtins.' + type + '.' + word[0]))) return null;
  const packs = importedPacks([doc, ...previous], catalog);
  const common = COMMON.map((name) => catalog.names.get(name)).filter((e) => e && packs.has(e.pack.id));
  const members = new Set(common.map((owner) => catalog.member(owner, word[0])).filter(Boolean));
  return members.size === 1 ? { entry: [...members][0] } : null;
}

module.exports = { fromEditor, moduleOf, receiverAt };
