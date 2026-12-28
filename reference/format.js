'use strict';

const { esc, link, markdown, markdownSections, markedCode, math } = require('./markup');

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
  /^(parameters|params|fields|other parameters|args?|arguments?|call arguments|keyword args|keyword arguments|properties|attributes)$/i.test(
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
    /((?::[\w:+-]+:)?)(`{1,2})([^`\n]+(?:\n[^`\n]+)?)\2(_{0,2})|\[([^\]\n]+)\]\((https?:[^)\s]+)\)|\*\*([^*\s](?:[^*\n]*[^*\s])?)\*\*|(?<![\w*\\])\*([A-Za-z_]\w*)\*(?![\w*])/g;
  let out = '',
    end = 0;
  const source = String(text).replace(/\[(`[^`\n]+`)\](?!\()/g, '$1'); // Hugging Face links to its own symbols this way.
  for (const m of source.matchAll(pattern)) {
    out += esc(source.slice(end, m.index));
    end = m.index + m[0].length;
    const [, role, , body, , label, url, bold, italic] = m;
    const target = body && /^([^<]*?)\s*<([^<>]+)>$/.exec(body);
    if (italic) out += '<em>' + esc(italic) + '</em>';
    else if (bold) out += '<strong>' + esc(bold) + '</strong>';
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
  // The descriptions in these sections can have headings of their own, which are indented further.
  const holds = (title, indent) => (isParam(title.replace(/:+$/, '')) || /^(?:returns|yields|raises)\b/i.test(title) ? indent : Infinity);
  const out = [{ title: '', lines: [] }],
    lines = body.replace(/^[ \t]*<\/?Tip\b[^>]*>[ \t]*$/gm, '').split(/\r?\n/);
  let fenced = false;
  let margin = Infinity;
  for (let i = 0; i < lines.length; i++) {
    const title = lines[i].trim();
    const indent = lines[i].length - lines[i].trimStart().length;
    if (title.startsWith('```')) fenced = !fenced;
    if (fenced) out[out.length - 1].lines.push(lines[i]);
    else if (title && /^[=~^-]{3,}$/.test((lines[i + 1] || '').trim()) && !/^[=~^-]+$/.test(title)) {
      out.push({ title, lines: [] });
      margin = holds(title, indent);
      i++;
    } else if (
      indent <= margin &&
      /^(args?|arguments?|parameters|params|fields|properties|keyword args|keyword arguments|attributes|returns|yields|raises|examples?|notes?|shape|(?:input|output) shape|references|call arguments)::?$/i.test(
        title
      )
    ) {
      out.push({ title: title.replace(/:+$/, ''), lines: [], inline: true });
      margin = holds(title, indent);
    } else out[out.length - 1].lines.push(lines[i]);
  }
  return out;
}

// Sphinx fields (:param x: text) and Doxygen commands (@param x text) describe parameters line by line.
function fieldsOf(body) {
  const pattern =
    /^(\s*)(?::(param|parameter|arg|argument|key|keyword|type|returns?|rtype|raises?|except|exception|yields?)\b\s*([^:\n]*):|@(param|returns?|return|throws)\b(?:\[[\w,]+\])?(?:\s+(?=\w+))?)\s*(.*)$/;
  const rest = [],
    rows = [],
    types = {},
    others = {};
  let lines = null,
    margin = 0,
    wrapped = false;
  const doxygen = /^[ \t]*\*?[ \t]*@param\b/m.test(body);
  for (const original of body.split('\n')) {
    const line = doxygen ? original.replace(/^(\s*)\* ?(?=\s|@|\w|$)/, '$1') : original;
    const m = pattern.exec(line);
    if (m) {
      const role = m[2] || m[4];
      let subject = (m[3] || '').trim(),
        text = m[5];
      if (m[4] === 'param') [, subject, text] = /^(\w*)\s*(.*)$/.exec(m[5]);
      const words = subject.split(/\s+/);
      const name = words.pop().replace(/^\*+/, '').replace(/\\/g, '');
      lines = text ? [text] : [];
      margin = m[1].length;
      if (/^(?:param|parameter|arg|argument|key|keyword)$/.test(role)) {
        const known = rows.find((row) => row.names[0] === name);
        if (known) known.lines.push(...(known.lines.join(' ') === text ? [] : lines));
        else rows.push({ label: name, names: [name], type: words.join(' '), lines });
      } else if (role === 'type') types[name] = lines;
      else {
        const title = /^(?:return|rtype)/.test(role) ? 'Returns' : /^yield/.test(role) ? 'Yields' : 'Raises';
        if (subject) lines.unshift('`' + subject + '`: ' + (lines.shift() || ''));
        if (others[title]) others[title].push('', lines);
        else others[title] = [lines];
      }
    } else if (lines && line.trim() && (wrapped || doxygen || line.match(/^\s*/)[0].length > margin)) lines.push(line.trimStart());
    else {
      if (line.trim() || !doxygen) lines = null;
      rest.push(line);
    }
    // The next line can continue this one without any indentation.
    wrapped = Boolean(line.trim());
  }
  for (const row of rows) row.type ||= (types[row.names[0]] || []).join(' ');
  const sections = Object.entries(others).map(([title, parts]) => ({ title, lines: parts.flat() }));
  if (rows.length) sections.unshift({ title: 'Parameters', lines: [], rows });
  return { body: sections.length ? rest.join('\n') : body, sections };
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
    // Some lists give each parameter a bullet and put dashes before its description.
    const line = original.slice(indent).replace(/^[-*] +\**(\w+)\** *(\([^)]*\))? *(?:--|:) +/, '$1 $2: ').replace(/^(\w+)  +:/, '$1:');
    const m =
      /^(\*{0,2}[A-Za-z_]\w*(?:(?:\s*,\s*|\s+or\s+)\*{0,2}[A-Za-z_]\w*)*)\s*(?:\((.*?)\))?\s*:\s*(.*)$/.exec(
        line
      );
    if (m) {
      const names = m[1].split(/\s*,\s*|\s+or\s+/).map((n) => n.replace(/^\*+/, ''));
      // NumPy puts the type after a colon. Google-style docstrings put it in parentheses.
      const typedInParens = m[2] !== undefined || (googleStyle && !/^[\w, *]*\w :/.test(line));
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
function contents(entry, catalog, folded = false) {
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
        (!folded && (entry.kind === 'module' || members.length <= 12) ? ' open' : '') +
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
  const content = summarized(markdown(body, catalog), catalog);
  const headings = [...content.matchAll(/<h3 data-anchor="([^"]*)">([^]*?)<\/h3>/g)];
  const outline =
    headings.length > 2
      ? '<details class="ref-section ref-outline" data-section="outline"><summary>On this page <span class="ref-count">' + headings.length +
        '</span></summary><ul class="ref-members">' +
        headings.map((h) => '<li><a href="#' + h[1] + '">' + h[2].replace(/<\/?a\b[^>]*>/g, '') + '</a></li>').join('') +
        '</ul></details>'
      : '';
  const html =
    '<section class="ref-card ref-guide"><div class="ref-meta"><span class="ref-kind">Guide</span><span>' +
    esc((label + ' ' + version).trim()) + ' · Official documentation</span></div>' +
    '<h2 class="ref-heading">' + esc(entry.title) + '</h2>' +
    '<nav class="ref-path" aria-label="Location">' + path.join('<span class="ref-dot"> › </span>') + '</nav>' +
    outline +
    '<div class="ref-markdown">' + content + '</div>' +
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
    // Neither the banner of generated files nor the links that Pydantic adds describe anything.
    .replace(/^(?:DO NOT EDIT\b.*|!!! abstract "Usage Documentation"(?: \[[^\]]*\]\([^)]*\)?)?\s*)/, '')
    .replace(/^\.\. (\w)([\w-]*)::\s*/, (_, first, rest) => first.toUpperCase() + rest + ': ')
    .replace(/^((?:[^`]|(`+)[^`]+\2(?!`))*?)(?::[\w:]+:)?`+~?([^`]*)$/, '$1$3');

// The names in a signature, without what their defaults and annotations contain.
function argumentsOf(sig) {
  const names = new Set();
  let depth = 0,
    part = '';
  for (const c of sig.slice(sig.indexOf('(') + 1) + ',') {
    if (c === ',' && depth <= 0) {
      const name = /^\s*\**([A-Za-z_]\w*)/.exec(part)?.[1];
      if (name && !/^(?:self|cls)$/.test(name)) names.add(name);
      part = '';
    } else {
      if ('([{'.includes(c)) depth++;
      if (')]}'.includes(c) && --depth < 0) depth = -99;
      if (depth >= 0) part += c;
    }
  }
  return sig.includes('(') ? names : new Set();
}

function docstringSections(source) {
  const { body, sections: fields } = fieldsOf(
    source.replace(/^DO NOT EDIT\.\s*(?:This file was autogenerated\.[^]*?overwritten\.\s*)?/, '')
      .replace(/^!!! abstract "Usage Documentation"\n\s+\[[^\]]*\]\([^)]*\)\s*/, '')
  );
  const [intro, ...sections] = sectionsOf(body);
  for (const s of sections) if (isParam(s.title)) s.rows = parameterRows(s.lines, s.inline);
  return [intro, ...fields, ...sections];
}

// Websites list the members of a module next to their summaries, which come from the members themselves.
const summarized = (html, catalog) =>
  html.replace(/<li>(<a href="#" data-ref-open="([^"]+)"[^>]*>(?:(?!<\/a>).)*<\/a>)<\/li>/g, (whole, link, name) => {
    const text = summarize(shorten(catalog.names.get(name)?.summary || ''));
    return text && !catalog.names.get(name).guide ? '<li>' + link + ' <span class="ref-about">' + inline(text) + '</span></li>' : whole;
  });

// Sentences between Python sessions read as text. What a session prints stays with it.
function examples(text, refer) {
  const out = [];
  let code = [];
  const flush = () => {
    if (code.length) out.push('<pre class="ref-example"><code>' + markedCode(code.join('\n\n')) + '</code></pre>');
    code = [];
  };
  const parts = text.includes('>>> ') ? text.split(/\n[ \t]*\n/) : [text];
  for (const part of parts) {
    const said = parts.length > 1 && !/^\s*(?:>>>|\.\.\.) /m.test(part) && /^(?:[A-Z:`*]|\d+[.)] )[^]*[a-z`)][^]*[.:]\s*$/.test(part) &&
      (part.match(/(?:^|\s)[a-z]{2,}(?=[\s,.:;]|$)/g) || []).length > 2 && !/\S {3,}\S/.test(part);
    if (!said) code.push(part);
    else {
      flush();
      out.push(prose(part, refer));
    }
  }
  flush();
  return out.join('');
}

// What a reader sees for each section of a docstring.
function docstringParts(entry, body, refer) {
  return docstringSections(body).map((s) => {
    const text = s.lines.join('\n').trim();
    if (!s.title) {
      let intro = text;
      // NumPy ufuncs and extension types often repeat a multi-line signature before the first paragraph.
      if (/^[\w.]+\(/.test(intro) && intro.includes('\n\n')) intro = intro.slice(intro.indexOf('\n\n') + 2).trim();
      const head = intro.split(/\n\s*\n/, 1)[0];
      if (head?.replace(/\s+/g, ' ').trim() === entry.summary) intro = intro.slice(head.length).trim();
      return { title: '', html: prose(intro, refer) };
    }
    const html = s.rows
      ? definitionList(s.rows, refer)
      : isExample(s.title)
        ? /^\s*```/m.test(text)
          ? prose(text, refer)
          : examples(text, refer)
        : prose(s.lines.join('\n'), refer);
    return { title: s.title, html, open: isParam(s.title) || isExample(s.title) };
  });
}

function formatEntry(entry, body, catalog, related = {}) {
  if (entry.guide) return formatGuide(entry, body, catalog);
  const { official, home, published, calls, referred, inherited = [], guides: linked = [] } = related;
  // The website of Python names the arguments the way its text does. Other references leave some signatures out.
  const called = calls && (entry.pack.id === 'python' || !entry.sig?.includes('('));
  const callee = (entry.sig?.split('(')[0] || entry.name).replace(/^builtins\./, '');
  const sig = called ? calls.map((call) => call.replace(/^[^(]*/, callee)).join('\n') : entry.sig || '';
  const refer = linker(entry, catalog);
  const officialParts = (text) =>
    markdownSections(text, catalog)
      .filter((s) => s.html.trim())
      .map((s) => ({ ...s, html: '<div class="ref-markdown">' + summarized(s.html, catalog) + '</div>', open: !/^Method call format/.test(s.title) }));
  const parts = official ? officialParts(official) : docstringParts(entry, body, refer);
  if (referred) {
    // A text that only names another function is followed by the text of that function.
    const { entry: source, body: text } = referred;
    const summary = source.summary && !referred.official ? '<p class="ref-summary">' + inline(summarize(source.summary), linker(source, catalog)) + '</p>' : '';
    const form = source.sig && source.sig !== sig ? '<pre class="ref-signature"><code>' + markedCode(source.sig) + '</code></pre>' : '';
    parts.push(
      { title: '', html: '<p class="ref-from">From ' + openLink(source.name, source.name) + ':</p>' + form + summary },
      ...(referred.official ? officialParts(referred.official) : docstringParts(source, text, linker(source, catalog)))
    );
  }
  const args = new Set(sig.split(called ? '\n' : /$^/).flatMap((call) => [...argumentsOf(call)])),
    params = new Set();
  const collect = (html) => {
    for (const m of html.matchAll(/<dl class="ref-definition"[^>]*data-params="([^"]*)"/g)) for (const n of m[1].split(' ')) params.add(n);
  };
  for (const part of parts) collect(part.html);
  for (const base of inherited) {
    const rows = docstringSections(base.body)
      .filter((s) => s.rows && !/^attributes$/i.test(s.title))
      .flatMap((s) => s.rows)
      .filter((row) => row.names?.some((n) => args.has(n) && !params.has(n)));
    if (!rows.length) continue;
    const html = definitionList(rows, linker(base.entry, catalog));
    collect(html);
    const last = parts.findLastIndex((p) => isParam(p.title) || !p.title);
    parts.splice(last + 1, 0, { title: 'Parameters from ' + base.entry.name.split('.').pop(), html, open: false });
  }
  const mentions = (html) => [...html.matchAll(/<(code|em)>(\w+)<\/\1>/g)].map((m) => m[2]);
  if (official) {
    // The docstring still helps with arguments that the website says nothing about.
    const told = new Set([...params, ...parts.flatMap((part) => mentions(part.html))]);
    const untold = new Set([...args].filter((n) => !told.has(n)));
    const rows = untold.size ? docstringSections(body).flatMap((s) => s.rows || []).filter((row) => row.names?.some((n) => untold.has(n))) : [];
    const described = new Set(rows.flatMap((row) => row.names));
    const passages = untold.size
      ? body.split(/\n\s*\n/).map((text) => prose(text, refer)).filter((html) => mentions(html).some((n) => untold.has(n) && !described.has(n)))
      : [];
    const html = definitionList(rows, refer) + passages.join('');
    collect(html);
    if (html) parts.push({ title: 'Arguments that only the docstring describes', html, open: false });
  }
  // Arguments that only the text describes are highlighted where it mentions them.
  const missing = new Set([...args].filter((n) => !params.has(n)));
  for (const part of parts) {
    part.html = part.html.replace(/<(code|em)>(\w+)<\/\1>/g, (whole, tag, name) => {
      if (!missing.has(name)) return whole;
      params.add(name);
      return '<' + tag + ' data-param-mention="' + name + '">' + name + '</' + tag + '>';
    });
  }
  // The summary can be cut short. The text that follows then has all of it.
  const plain = (text) => text.replace(/<[^>]*>|&\w+;|[\s`*]|\W+$/g, '');
  const opening = plain(inline(summarize(entry.summary || ''), refer));
  const repeated = entry.summary?.length > 150 && parts[0] && !parts[0].title && plain(parts[0].html).startsWith(opening);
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
  const origin = official
    ? 'Official documentation'
    : published
      ? 'Official API reference' + (entry.pack.local ? ', from your environment' : '')
      : entry.pack.local
        ? 'Your environment'
        : entry.pack.kind === 'starter'
          ? 'Starter reference'
          : parts.some((part) => part.html.trim()) || entry.summary
            ? 'Built-in documentation'
            : entry.kind === 'module'
              ? 'Contents'
              : 'No description available';
  const quick = parts.findIndex((s) => /^quick example/i.test(s.title));
  const jumps = [
    ['Parameters', parts.findIndex((s) => isParam(s.title))],
    ['Returns', parts.findIndex((s) => /^(?:returns|yields)$/i.test(s.title))],
    ['Examples', quick >= 0 ? quick : parts.findIndex((s) => isExample(s.title))]
  ].filter((j) => j[1] >= 0);
  const nav = jumps.length
    ? '<nav class="ref-jumps" aria-label="Jump to documentation section">' +
      jumps
        .map(([label, i]) => '<button data-section-jump="' + i + '">' + label + '</button>')
        .join('') +
      '</nav>'
    : '';
  const details = parts
    .map((s, i) =>
      s.title
        ? '<details class="ref-section" data-section="' + i + '"' + (s.open ? ' open' : '') + '><summary' +
          (s.anchor ? ' data-anchor="' + esc(s.anchor) + '"' : '') + '>' + esc(s.title) + '</summary>' + s.html + '</details>'
        : s.html
    )
    .join('');
  const homes = entry.name.includes('.') ? [] : catalog.guidePacks(entry).map((p) => catalog.names.get(p.id.replace(/_guide$/, ':'))).filter(Boolean);
  const pages = [...homes, ...linked.filter((g) => !homes.includes(g) && g !== home)];
  const guides = pages.length
    ? '<details class="ref-section" data-section="guides" open><summary>Guides and tutorials</summary><ul class="ref-members ref-guides">' +
      pages
        .map((g) => '<li>' + openLink(g.name, g.title) + '<span>' + esc(homes.includes(g) ? 'All ' + g.pack.count + ' pages of the ' + g.pack.label + ' documentation' : shorten(g.summary) || g.pack.label) + '</span></li>')
        .join('') +
      '</ul></details>'
    : '';
  // The list of members folds only when the page of the website already has most of them.
  const members = (catalog.children.get(entry.name) || []).filter((e) => e.kind !== 'module');
  const listed = Boolean(home) && members.filter((e) => details.includes('data-ref-open="' + e.name + '"')).length > members.length / 3;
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
    entry.summary && !official && !repeated && !/^(?:\w+=[^ ]*,?\s*)+\)/.test(entry.summary)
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
    (sig && sig !== entry.name
      ? '<pre class="ref-signature"><code>' + markedCode(sig, params, args) + '</code></pre>'
      : '') +
    inherits +
    summary +
    nav +
    details +
    guides +
    contents(entry, catalog, listed) +
    '</section>';
  return { name: entry.name, owner: owner?.link, parent: catalog.parentOf(entry), html };
}
module.exports = { formatEntry };
