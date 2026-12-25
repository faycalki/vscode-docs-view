'use strict';

const { esc, link, markdown, markedCode, math } = require('./markup');

const kindLabels = {
  class: 'Class',
  method: 'Method',
  attribute: 'Attribute',
  accessor: 'Accessor',
  function: 'Function',
  callable: 'Callable',
  module: 'Module',
  constant: 'Constant',
  syntax: 'Python syntax',
  guide: 'Guide'
};
const isParam = (title) =>
  /^(parameters|other parameters|args|arguments|call arguments|keyword args|keyword arguments|attributes)$/i.test(
    title
  );
const isExample = (title) => /^(?:quick )?examples?$/i.test(title);

// Docstrings name other symbols by role, by code span, or relative to the module they are in.
function linker(entry, catalog) {
  const scopes = [];
  if (!entry.topic && !entry.guide) {
    for (const base of [entry, ...catalog.basesOf(entry)])
      for (let path = base.name; path; path = path.slice(0, Math.max(0, path.lastIndexOf('.'))))
        if (!scopes.includes(path)) scopes.push(path);
  }
  return (name, label, role) => {
    const plain = '<code>' + esc(label) + '</code>';
    const path = name.replace(/^[~.!]+|\(\)$/g, '');
    if (!/^[A-Za-z_][\w.]*$/.test(path) || entry.guide) return plain;
    // A single lowercase word in a code span is usually an argument, not a function.
    if (!role && !path.includes('.') && !name.endsWith('()') && !/^[A-Z][a-z]/.test(path)) return plain;
    let found = path.includes('.') ? catalog.find(path) : undefined;
    for (let i = 0; !found && i < scopes.length; i++) found = catalog.names.get(scopes[i] + '.' + path);
    return found && found !== entry ? link(found.name, plain, found.name) : plain;
  };
}

const literal = (name, label) => '<code>' + esc(label) + '</code>';

// Render inline code, cross-references, web links, formulas and bold text, leaving all other text literal.
function inline(text, refer = literal) {
  const pattern =
    /((?::[\w:+-]+:)?)(`{1,2})([^`\n]+(?:\n[^`\n]+)?)\2(_{0,2})|\[([^\]\n]+)\]\((https?:[^)\s]+)\)|\*\*([^*\s](?:[^*\n]*[^*\s])?)\*\*/g;
  let out = '',
    end = 0;
  const source = String(text).replace(/\[(`[^`\n]+`)\](?!\()/g, '$1'); // Hugging Face links to its own symbols this way.
  for (const m of source.matchAll(pattern)) {
    out += esc(source.slice(end, m.index));
    end = m.index + m[0].length;
    const [, role, , body, , label, url, bold] = m;
    const target = body && /^([^<]*?)\s*<([^<>]+)>$/.exec(body);
    if (bold) out += '<strong>' + esc(bold) + '</strong>';
    else if (url) out += '<a href="' + esc(url) + '">' + esc(label.replace(/`/g, '')) + '</a>';
    else if (role === ':math:') out += math(body, false);
    else if (target && /^https?:/.test(target[2])) out += '<a href="' + esc(target[2]) + '">' + esc(target[1] || target[2]) + '</a>';
    else if (/^:(?:ref|doc|term|std:\w+):$/.test(role)) out += esc(target ? target[1] : body);
    else if (target && role) out += refer(target[2], target[1], role);
    else out += refer(body, body.replace(role || /\w\.\w/.test(body) ? /^~/ : /^$/, ''), role);
  }
  return out + esc(source.slice(end));
}

// Docstrings wrap near column 80. The panel is often narrower, so whole paragraphs wrap better there.
function reflow(text) {
  const table = (line) => /\S {2,}\S|\||[=-]{4}/.test(line.trim());
  const starts = (line) => /^\s*(?:[-*+•] |\d+[.)] |\.\. |:\w+ |>>>|\w[\w ,*]*:(?:\s|$))/.test(line);
  const out = [];
  let last = '';
  for (const line of text.split('\n')) {
    if (last.trim().length > 45 && line.trim() && !table(last) && !table(line) && !starts(line) && !/::?$/.test(last))
      out.push(out.pop() + ' ' + line.trim());
    else out.push(line);
    last = line;
  }
  return out.join('\n');
}

// Reference text mixes Markdown fences, doctest prompts and Sphinx directives with plain paragraphs.
function prose(text, refer) {
  const out = [];
  let plain = [],
    code = null,
    formula = null;
  const flush = () => {
    const content = plain.join('\n').trim();
    if (content) out.push('<div class="ref-prose">' + inline(reflow(content), refer) + '</div>');
    plain = [];
  };
  const close = () => {
    const indent = Math.min(...code.lines.filter((l) => l.trim()).map((l) => l.match(/^\s*/)[0].length), 99);
    const source = code.lines.map((l) => l.slice(indent)).join('\n').trim();
    if (source) out.push('<pre class="ref-example"><code>' + markedCode(source) + '</code></pre>');
    code = null;
  };
  const solve = () => {
    flush();
    // A blank line starts another equation.
    for (const part of formula.lines.join('\n').split(/\n\s*\n/)) out.push(math(part, true));
    formula = null;
  };
  for (const line of text.split('\n')) {
    if (formula) {
      if (!line.trim() || line.match(/^\s*/)[0].length > formula.indent) {
        if (!/^\s*:[\w-]+:/.test(line)) formula.lines.push(line);
        continue;
      }
      solve();
    }
    const fence = /^\s*```/.test(line);
    if (code?.fenced ? fence : code && !line.trim()) close();
    else if (code) code.lines.push(line);
    else if (fence || /^\s*>>> /.test(line)) {
      flush();
      code = { fenced: fence, lines: fence ? [] : [line] };
    } else {
      const directive = /^\s*\.\. ([\w-]+)::\s*(.*)$/.exec(line);
      if (!directive) plain.push(line);
      else if (directive[1] === 'math') formula = { indent: line.match(/^\s*/)[0].length, lines: [directive[2]] };
      else if (/^(?:image|figure|plot|index|currentmodule)$/.test(directive[1])) continue;
      else if (/^(?:code|code-block|testcode|autosummary)$/.test(directive[1])) plain.push(directive[2]);
      else if (/^version(?:added|changed)$/.test(directive[1]))
        plain.push((directive[1] === 'versionadded' ? 'Added' : 'Changed') + ' in version ' + directive[2]);
      else plain.push(directive[1][0].toUpperCase() + directive[1].slice(1).replace(/-/g, ' ') + ': ' + directive[2]);
    }
  }
  if (code) close();
  if (formula) solve();
  flush();
  return out.join('');
}

function sectionsOf(body) {
  const out = [{ title: '', lines: [] }],
    lines = body.replace(/^[ \t]*<\/?Tip\b[^>]*>[ \t]*$/gm, '').split(/\r?\n/);
  let fenced = false;
  for (let i = 0; i < lines.length; i++) {
    const title = lines[i].trim();
    if (title.startsWith('```')) fenced = !fenced;
    if (fenced) out[out.length - 1].lines.push(lines[i]);
    else if (title && /^[=~^-]{3,}$/.test((lines[i + 1] || '').trim()) && !/^[=~^-]+$/.test(title)) {
      out.push({ title, lines: [] });
      i++;
    } else if (
      /^(args|arguments|parameters|keyword args|keyword arguments|attributes|returns|yields|raises|examples?|notes?|shape|(?:input|output) shape|references|call arguments)::?$/i.test(
        title
      )
    ) {
      out.push({ title: title.replace(/:+$/, ''), lines: [] });
    } else out[out.length - 1].lines.push(lines[i]);
  }
  return out;
}

function parameterRows(lines, googleStyle) {
  const indent = (lines.find((l) => l.trim()) || '').match(/^\s*/)[0].length;
  const rows = [];
  let row;
  for (const original of lines) {
    if (original.trim() && original.match(/^\s*/)[0].length < indent) {
      // Text that returns to the margin has left the list of parameters.
      if (row?.names || !row) rows.push((row = { lines: [] }));
      row.lines.push(original);
      continue;
    }
    const line = original.slice(indent);
    const m =
      /^(\*{0,2}[A-Za-z_]\w*(?:(?:\s*,\s*|\s+or\s+)\*{0,2}[A-Za-z_]\w*)*)\s*(?:\((.*?)\))?\s*:\s*(.*)$/.exec(
        line
      );
    if (m) {
      const names = m[1].split(/\s*,\s*|\s+or\s+/).map((n) => n.replace(/^\*+/, ''));
      // NumPy puts the type after a colon. Google-style docstrings put it in parentheses.
      const typedInParens = m[2] !== undefined || googleStyle;
      row = {
        label: m[1],
        names,
        type: typedInParens ? m[2] : m[3],
        lines: typedInParens && m[3] ? [m[3]] : []
      };
      rows.push(row);
    } else {
      if (!row) {
        row = { lines: [] };
        rows.push(row);
      }
      row.lines.push(line);
    }
  }
  return rows;
}

function ownerOf(e, catalog) {
  if (!['method', 'attribute', 'accessor'].includes(e.kind)) return;
  const parts = e.name.split('.');
  let immediate;
  for (let i = parts.length - 1; i > 0; i--) {
    const path = parts.slice(0, i).join('.');
    const parent = catalog.names.get(path);
    if (i === parts.length - 1)
      immediate = { path, link: parent && parent.kind !== 'module' ? path : undefined };
    if (parent?.kind === 'class') return { path, link: path };
  }
  return immediate;
}

// Every part of a dotted name except the last opens the page for that module or class.
function breadcrumb(name, catalog) {
  const parts = name.split('.');
  return parts
    .map((part, i) => {
      const path = parts.slice(0, i + 1).join('.');
      return i < parts.length - 1 && catalog.names.has(path)
        ? openLink(path, part)
        : '<span>' + esc(part) + '</span>';
    })
    .join('<span class="ref-dot">.</span>');
}
const openLink = (name, label) =>
  '<button data-ref-open="' + esc(name) + '" title="Open ' + esc(name) + '">' + esc(label) + '</button>';

const groups = [
  ['Submodules', ['module']],
  ['Classes', ['class']],
  ['Functions', ['function', 'callable']],
  ['Methods', ['method']],
  ['Attributes', ['attribute', 'accessor']],
  ['Constants', ['constant']],
  ['Other names', ['symbol']]
];
function contents(entry, catalog) {
  const children = catalog.children.get(entry.name) || [];
  return groups
    .map(([title, kinds]) => {
      const members = children.filter((e) => kinds.includes(e.kind || 'symbol'));
      if (!members.length) return '';
      members.sort((a, b) => a.leaf.localeCompare(b.leaf));
      const label = (e) => e.name.slice(entry.name.length + 1);
      // A one-line summary helps in a module of ordinary size. Thousands of them only slow the page.
      const list =
        members.length > 400
          ? '<div class="ref-names">' + members.map((e) => openLink(e.name, label(e))).join(' ') + '</div>'
          : '<ul class="ref-members">' +
            members
              .map((e) => {
                const text = summarize(shorten(e.summary));
                return '<li>' + openLink(e.name, label(e)) + (text ? '<span>' + inline(text) + '</span>' : '') + '</li>';
              })
              .join('') +
            '</ul>';
      return (
        '<details class="ref-section" data-section="' + title + '"' +
        (entry.kind === 'module' || members.length <= 12 ? ' open' : '') +
        '><summary>' + title + ' <span class="ref-count">' + members.length + '</span></summary>' + list + '</details>'
      );
    })
    .join('');
}

function definitionList(rows, refer) {
  return rows
    .map((row) => {
      const text = row.lines.join('\n').trim();
      if (!row.names) return prose(text, refer);
      return (
        '<dl class="ref-definition" tabindex="-1" data-params="' +
        esc(row.names.join(' ')) +
        '"><dt><strong>' +
        esc(row.label) +
        '</strong>' +
        (row.type ? '<span class="ref-type">' + inline(row.type.replace(/\*(\w+)\*/g, '$1'), refer) + '</span>' : '') +
        '</dt>' +
        (text ? '<dd>' + (/^\s*(?:\.\. |```|>>> )/m.test(text) ? prose(text, refer) : inline(reflow(text.replace(/^[ \t]+/gm, '')), refer)) + '</dd>' : '') +
        '</dl>'
      );
    })
    .join('');
}

// The project's own page for a guide, or a list of the guides in one of its folders.
function formatGuide(entry, body, catalog) {
  const { label, version } = entry.pack;
  const above = [];
  for (let name = catalog.parentOf(entry); name; name = catalog.parentOf(catalog.names.get(name))) above.unshift(name);
  const path = above.map((name) => {
    const parent = catalog.names.get(name);
    return openLink(name, parent.guide ? (name.endsWith(':') ? label + ' guides' : parent.title) : name);
  });
  const children = (catalog.children.get(entry.name) || []).slice().sort((a, b) => a.title.localeCompare(b.title, 'en', { numeric: true }));
  const inside = (e) => (catalog.children.get(e.name) || []).length;
  const list = (title, entries, open) =>
    entries.length
      ? '<details class="ref-section" data-section="' + title + '"' + (open ? ' open' : '') + '><summary>' + title +
        ' <span class="ref-count">' + entries.length + '</span></summary><ul class="ref-members ref-guides">' +
        entries
          .map((e) => '<li>' + openLink(e.name, e.title) + (inside(e) ? ' <span class="ref-count">' + inside(e) + '</span>' : '') +
            (e.summary ? '<span>' + esc(shorten(e.summary)) + '</span>' : '') + '</li>')
          .join('') +
        '</ul></details>'
      : '';
  const html =
    '<section class="ref-card ref-guide"><div class="ref-meta"><span class="ref-kind">Guide</span><span>' +
    esc((label + ' ' + version).trim()) + ' · Official documentation</span></div>' +
    '<h2 class="ref-heading">' + esc(entry.title) + '</h2>' +
    '<nav class="ref-path" aria-label="Location">' + path.join('<span class="ref-dot"> › </span>') + '</nav>' +
    '<div class="ref-markdown">' + markdown(body, catalog) + '</div>' +
    list('Topics', children.filter(inside), !body || entry.name.endsWith(':')) +
    list('Pages', children.filter((e) => !inside(e)), !body || children.length <= 12) +
    (entry.link ? '<p class="ref-source"><a href="' + esc(entry.link) + '">Source of this page on GitHub</a></p>' : '') +
    '</section>';
  const parent = catalog.names.get(catalog.parentOf(entry));
  return { name: entry.name, title: entry.title, parent: parent?.name, parentTitle: parent?.title, html };
}

const shorten = (text) => (text.length > 110 ? text.slice(0, 107).trimEnd() + '…' : text);
// Summaries are one line, sometimes cut within a cross-reference, and can start with a directive.
const summarize = (text) =>
  text
    .replace(/^\.\. (\w)([\w-]*)::\s*/, (_, first, rest) => first.toUpperCase() + rest + ': ')
    .replace(/^((?:[^`]|(`+)[^`]+\2(?!`))*?)(?::[\w:]+:)?`+~?([^`]*)$/, '$1$3');

function formatEntry(entry, body, catalog, related = { official: '', guides: [] }) {
  if (entry.guide) return formatGuide(entry, body, catalog);
  const refer = linker(entry, catalog);
  const sections = sectionsOf(body),
    params = new Set();
  for (const s of sections) {
    if (isParam(s.title)) {
      s.rows = parameterRows(
        s.lines,
        /^(?:args|arguments|call arguments|keyword args|keyword arguments)$/i.test(s.title)
      );
      for (const row of s.rows) for (const n of row.names || []) params.add(n);
    }
  }
  const owner = ownerOf(entry, catalog),
    leaf = entry.name.split('.').pop();
  let heading = esc(entry.topic ? entry.name.slice(8) : leaf);
  if (owner) {
    const label = esc(owner.path.split('.').pop());
    const root = owner.link
      ? '<button data-ref-open="' +
        esc(owner.link) +
        '" class="ref-owner ref-owner-link" title="Open ' +
        esc(owner.link) +
        '">' +
        label +
        '</button>'
      : '<strong class="ref-owner">' + label + '</strong>';
    heading =
      root +
      '<span class="ref-dot">.</span><span class="ref-member">' +
      esc(entry.name.slice(owner.path.length + 1)) +
      '</span>';
  } else if (entry.kind === 'class') heading = '<strong class="ref-owner">' + heading + '</strong>';
  const origin = entry.pack.local
    ? 'Your environment'
    : entry.pack.kind === 'starter'
      ? 'Starter reference'
      : 'Bundled reference';
  const quick = sections.findIndex((s) => /^quick example/i.test(s.title));
  const jumps = [
    ['Parameters', sections.findIndex((s) => isParam(s.title))],
    ['Returns', sections.findIndex((s) => /^(?:returns|yields)$/i.test(s.title))],
    ['Examples', quick >= 0 ? quick : sections.findIndex((s) => isExample(s.title))]
  ].filter((j) => j[1] >= 0);
  const nav = jumps.length
    ? '<nav class="ref-jumps" aria-label="Jump to documentation section">' +
      jumps
        .map(([label, i]) => '<button data-section-jump="' + i + '">' + label + '</button>')
        .join('') +
      '</nav>'
    : '';
  const details = sections
    .map((s, i) => {
      const text = s.lines.join('\n').trim();
      if (!s.title) {
        let intro = text;
        // NumPy ufuncs and extension types often repeat a multi-line signature before the first paragraph.
        if (/^[\w.]+\(/.test(intro) && intro.includes('\n\n'))
          intro = intro.slice(intro.indexOf('\n\n') + 2).trim();
        const head = intro.split(/\n\s*\n/, 1)[0];
        if (head?.replace(/\s+/g, ' ').trim() === entry.summary) intro = intro.slice(head.length).trim();
        return prose(intro, refer);
      }
      const content = s.rows
        ? definitionList(s.rows, refer)
        : isExample(s.title)
          ? /^\s*```/m.test(text)
            ? prose(text, refer)
            : '<pre class="ref-example"><code>' + markedCode(text) + '</code></pre>'
          : prose(s.lines.join('\n'), refer);
      return (
        '<details class="ref-section" data-section="' +
        i +
        '"' +
        (isParam(s.title) || isExample(s.title) ? ' open' : '') +
        '><summary>' +
        esc(s.title) +
        '</summary>' +
        content +
        '</details>'
      );
    })
    .join('');
  const official = related.official && '<div class="ref-markdown">' + markdown(related.official, catalog) + '</div>';
  const homes = entry.name.includes('.') ? [] : catalog.guidePacks(entry).map((p) => catalog.names.get(p.id.replace(/_guide$/, ':'))).filter(Boolean);
  const pages = [...homes, ...related.guides.filter((g) => !homes.includes(g))];
  const guides = pages.length
    ? '<details class="ref-section" data-section="guides" open><summary>Guides and tutorials</summary><ul class="ref-members ref-guides">' +
      pages
        .map((g) => '<li>' + openLink(g.name, g.title) + '<span>' + esc(homes.includes(g) ? 'All ' + g.pack.count + ' pages of the ' + g.pack.label + ' documentation' : shorten(g.summary) || g.pack.label) + '</span></li>')
        .join('') +
      '</ul></details>'
    : '';
  const tag = kindLabels[entry.kind] || 'Reference';
  const title = '<h2 class="ref-heading">' + heading + '</h2>';
  const canonical = entry.topic
    ? ''
    : '<nav class="ref-path" aria-label="Location">' + breadcrumb(entry.name, catalog) + '</nav>';
  const bases = catalog.basesOf(entry);
  const inherits = bases.length
    ? '<div class="ref-bases">Inherits from ' +
      bases.slice(0, 6).map((b) => openLink(b.name, b.name.split('.').pop())).join(', ') +
      '</div>'
    : '';
  const summary =
    entry.summary && !/^(?:\w+=[^ ]*,?\s*)+\)/.test(entry.summary)
      ? '<p class="ref-summary">' + inline(summarize(entry.summary), refer) + '</p>'
      : '';
  const html =
    '<section class="ref-card"><div class="ref-meta"><span class="ref-kind">' +
    esc(tag) +
    '</span><span>' +
    esc(entry.pack.label) +
    ' ' +
    esc(entry.pack.version) +
    ' · ' +
    origin +
    '</span></div>' +
    title +
    canonical +
    (entry.sig && entry.sig !== entry.name
      ? '<pre class="ref-signature"><code>' + markedCode(entry.sig, params) + '</code></pre>'
      : '') +
    inherits +
    summary +
    (official ? official + (details.replace(/<[^>]*>/g, '').trim()
      ? '<details class="ref-section" data-section="docstring"><summary>Docstring</summary>' + nav + details + '</details>' : '')
      : nav + details) +
    guides +
    contents(entry, catalog) +
    '</section>';
  return { name: entry.name, owner: owner?.link, parent: catalog.parentOf(entry), html };
}
module.exports = { formatEntry };
