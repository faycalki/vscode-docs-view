'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');

const source = fs.readFileSync(require.resolve('../src/docsView.ts'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }
}).outputText;
const settle = () => new Promise((resolve) => setImmediate(resolve));
const page = (name) => ({
  name, html: '<p>' + name + '</p>', parent: name.split('.').slice(0, -1).join('.') || undefined
});

function setup() {
  const events = {};
  const listen = (name) => (callback) => { events[name] = callback; };
  const ignore = () => {};
  const window = {
    onDidChangeActiveTextEditor: listen('editor'),
    onDidChangeTextEditorSelection: ignore,
    onDidChangeActiveNotebookEditor: ignore,
    onDidChangeNotebookEditorSelection: listen('cell')
  };
  const vscode = {
    window,
    workspace: { onDidChangeTextDocument: ignore, onDidChangeNotebookDocument: ignore, onDidChangeConfiguration: ignore },
    commands: { executeCommand: async (id) => id === 'vscode.executeHoverProvider' ? window.hover : undefined },
    Uri: { joinPath: (...segments) => segments.join('/') },
    CancellationTokenSource: class {
      token = { isCancellationRequested: false };
      cancel() { this.token.isCancellationRequested = true; }
      dispose() {}
    }
  };
  const modules = {
    vscode,
    './renderer': { Renderer: class { needsRender() {} render(_doc, hovers) { return hovers[0]; } } },
    '../reference/service': { settingEnabled: () => false }
  };
  const exports = {};
  vm.runInNewContext(compiled, { exports, require: (name) => modules[name] });
  const provider = new exports.DocsViewViewProvider('extension', {
    at: async () => window.activeTextEditor?.result ?? null, named: async (name) => page(name)
  }, { current: () => window.activeTextEditor });
  const messages = [];
  provider.resolveWebviewView({
    visible: true, onDidChangeVisibility: listen('visible'), onDidDispose: ignore,
    webview: { asWebviewUri: String, onDidReceiveMessage: listen('message'), postMessage: (data) => messages.push(data) }
  });
  events.message({ type: 'ready' });
  let version = 0;
  return {
    provider, events, last: () => messages.at(-1),
    move(result, hover = [], word = version + 1) {
      window.hover = hover;
      const range = { word, isEqual: (other) => other.word === word };
      window.activeTextEditor = {
        document: { uri: 'file.py', version: ++version, getWordRangeAtPosition: () => range },
        selection: { active: {} }, result
      };
      events.editor(window.activeTextEditor);
    },
    leaveEditor() { window.activeTextEditor = undefined; events.editor(undefined); },
    changeCell() { window.activeNotebookEditor = {}; events.cell({ notebookEditor: window.activeNotebookEditor }); }
  };
}

test('the first page replaces the hint, and empty file, notebook and hover results retain it', async () => {
  const view = setup();
  assert.equal(view.last().type, 'noContent');
  view.move(page('numpy.where'));
  await settle();
  view.move(null);
  await settle();
  view.leaveEditor();
  view.changeCell();
  view.events.message({ type: 'ready' });
  assert.equal(view.last().reference, 'numpy.where');
  view.move(null, ['<p>Native editor documentation</p>']);
  await settle();
  view.move(null);
  await settle();
  assert.equal(view.last().body, '<p>Native editor documentation</p>');
});

test('search survives focus, late lookups, cell changes and reopening, with independent tab navigation', async () => {
  const view = setup();
  let finish;
  view.move(new Promise((resolve) => { finish = resolve; }));
  await view.provider.showReference(page('pandas.DataFrame.groupby'));
  finish(page('obsolete'));
  view.changeCell();
  view.move(page('numpy.where'));
  view.events.visible();
  view.events.message({ type: 'ready' });
  await settle();
  assert.equal(view.last().tab, 'search');
  assert.equal(view.last().reference, 'pandas.DataFrame.groupby');
  view.events.message({ type: 'parent' });
  await settle();
  assert.equal(view.last().reference, 'pandas.DataFrame');
  view.leaveEditor(); // Focusing the sidebar can clear the active notebook editor.
  view.events.message({ type: 'tab', tab: 'cursor' });
  await settle();
  assert.equal(view.last().reference, 'numpy.where');
  view.events.message({ type: 'tab', tab: 'search' });
  assert.equal(view.last().reference, 'pandas.DataFrame');
  view.events.message({ type: 'back' });
  assert.equal(view.last().reference, 'pandas.DataFrame.groupby');
});

test('both tabs climb a dotted name and move back and forward through their own history', async () => {
  const view = setup();
  const send = async (type, name) => {
    view.events.message({ type, name });
    await settle();
    return view.last();
  };
  view.move(page('torch.nn.functional.relu'));
  await settle();
  assert.equal(view.last().parent, 'torch.nn.functional');
  assert.equal((await send('open', 'torch.nn.functional')).reference, 'torch.nn.functional');
  assert.equal((await send('parent')).reference, 'torch.nn');
  assert.equal(view.last().back, 'torch.nn.functional');
  assert.equal(view.last().forward, undefined);
  await send('back');
  assert.equal((await send('back')).reference, 'torch.nn.functional.relu');
  assert.equal(view.last().forward, 'torch.nn.functional');
  assert.equal((await send('back')).reference, 'torch.nn.functional.relu');
  assert.equal((await send('forward')).reference, 'torch.nn.functional');

  // Search keeps a separate trail that each new result extends.
  await view.provider.showReference(page('jax.numpy.where'));
  await send('parent');
  await view.provider.showReference(page('keras.layers.Dense'));
  assert.equal(view.last().back, 'jax.numpy');
  await send('back');
  assert.equal((await send('back')).reference, 'jax.numpy.where');
  assert.equal((await send('tab')).tab, 'search');
  view.events.message({ type: 'tab', tab: 'cursor' });
  assert.equal(view.last().reference, 'torch.nn.functional');
  assert.equal(view.last().forward, 'torch.nn');
});

test('the text of the editor waits until no page has been found', async () => {
  const view = setup();
  let found;
  view.move(new Promise((resolve) => { found = resolve; }), ['<p>Built-in text</p>']);
  await settle();
  assert.equal(view.last().type, 'noContent');
  found(page('pandas.DataFrame.fillna'));
  await settle();
  assert.equal(view.last().reference, 'pandas.DataFrame.fillna');
  assert.equal(view.last().hover, '<p>Built-in text</p>');
});

test('typing and refreshes keep the page being read, and a new symbol starts from it', async () => {
  const view = setup();
  view.move(page('torch.nn.Linear'), [], 'Linear');
  await settle();
  view.events.message({ type: 'parent' });
  await settle();
  view.move(page('torch.nn.Linear'), ['<p>Late hover</p>'], 'Linear');
  await settle();
  view.provider.refresh();
  await settle();
  assert.equal(view.last().reference, 'torch.nn');
  view.move(page('torch.optim.Adam'), [], 'Adam');
  await settle();
  assert.equal(view.last().reference, 'torch.optim.Adam');
  assert.equal(view.last().back, 'torch.nn');
  view.events.message({ type: 'back' });
  view.events.message({ type: 'back' });
  assert.equal(view.last().reference, 'torch.nn.Linear');
  assert.equal(view.last().hover, '<p>Late hover</p>');
  for (let i = 0; i < 70; i++) {
    view.move(page('module.symbol' + i));
    await settle();
  }
  let steps = 0;
  while (view.last().back) {
    view.events.message({ type: 'back' });
    steps++;
  }
  assert.equal(steps, 49);
});
