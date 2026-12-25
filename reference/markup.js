'use strict';
const katex = require('katex');
const { Marked } = require('marked');

const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  );
const unesc = (value) =>
  value.replace(/&(amp|lt|gt|quot|#39);/g, (_, name) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'" })[name]);

// Parameters with a description open it. The others can still be highlighted.
function markedCode(source, params = new Set(), names = params) {
  let end = 0,
    out = '';
  const tokens = /#.*$|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|\b\d+(?:\.\d+)?\b|[A-Za-z_]\w*/gm;
  for (const m of source.matchAll(tokens)) {
    const t = m[0];
    out += esc(source.slice(end, m.index));
    end = m.index + t.length;
    if (params.has(t))
      out +=
        '<button class="ref-param-link" data-param-jump="' +
        esc(t) +
        '" title="Read ' +
        esc(t) +
        '">' +
        esc(t) +
        '</button>';
    else if (names.has(t)) out += '<span data-param="' + esc(t) + '">' + esc(t) + '</span>';
    else {
      const category =
        t[0] === '#'
          ? 'comment'
          : /^['"]/.test(t)
            ? 'string'
            : /^(None|True|False|\d)/.test(t)
              ? 'literal'
              : /^(?:from|import|as|with|if|else|for|in|def|class|return|yield|await)$/.test(t)
                ? 'keyword'
                : '';
      out += category ? '<span class="ref-' + category + '">' + esc(t) + '</span>' : esc(t);
    }
  }
  return out + esc(source.slice(end));
}

// MathML needs no fonts or styles, and VS Code draws it itself.
function math(source, display) {
  let tex = source
    .trim()
    .replace(/\\label\{[^}]*\}/g, '')
    .replace(/\{eqnarray(\*?)\}/g, '{align$1}')
    .replace(/\\(?:text|textrm|textbf|texttt|mbox)\{[^{}$]*\}/g, (part) => part.replace(/(?<!\\)_/g, '\\_'));
  if (!tex) return '';
  if (display && /(?<!\\)&|\\\\/.test(tex) && !tex.includes('\\begin{')) tex = '\\begin{aligned}' + tex + '\\end{aligned}';
  try {
    const html = katex
      .renderToString(tex, { displayMode: display, output: 'mathml', strict: 'ignore', trust: false, macros: { ...macros } })
      // The sanitizer would show the TeX annotation as text.
      .replace(/<annotation[^>]*>[^]*?<\/annotation>|<\/?semantics>/g, '');
    return display ? '<div class="ref-math">' + html + '</div>' : html;
  } catch {
    // KaTeX does not know every LaTeX command. The source is still readable.
    return display ? '<pre class="ref-example"><code>' + esc(tex) + '</code></pre>' : '<code>' + esc(tex) + '</code>';
  }
}

const macros = {
  '\\norm': '\\left\\lVert#1\\right\\rVert',
  '\\fork': '\\begin{cases}#1&\\text{#2}\\\\#3&\\text{#4}\\end{cases}',
  '\\forkthree': '\\begin{cases}#1&\\text{#2}\\\\#3&\\text{#4}\\\\#5&\\text{#6}\\end{cases}',
  '\\vecthree': '\\begin{bmatrix}#1\\\\#2\\\\#3\\end{bmatrix}'
};

const slug = (text) =>
  unesc(text.replace(/<[^>]*>/g, '')).toLowerCase().replace(/[^\p{L}\p{N}_]+/gu, '-').replace(/^-+|-+$/g, '');

const python = /^(?:python3?|py|ipython3?|pycon|jupyter-execute)?$/i;
const marked = new Marked({
  renderer: {
    code(source, language) {
      const code = python.test((language || '').trim()) ? markedCode(source) : esc(source);
      return '<pre class="ref-example"><code>' + code + '</code></pre>\n';
    },
    heading(text, level) {
      const n = Math.min(6, level + 1);
      return '<h' + n + ' data-anchor="' + esc(slug(text)) + '">' + text + '</h' + n + '>\n';
    },
    table: (header, body) => '<div class="ref-table"><table><thead>' + header + '</thead><tbody>' + body + '</tbody></table></div>\n'
  }
});

// Guides are Markdown with links such as ref:torch.nn.Linear and doc:torch:notes/autograd#anchor.
// Formulas sit between private characters, which keeps Markdown from reading them.
function markdown(source, catalog) {
  const formulas = [];
  const held = source.replace(/\ue002([^]*?)\ue003|\ue000([^]*?)\ue001/g, (_, block, inline) => {
    formulas.push(block === undefined ? math(unesc(inline), false) : math(unesc(block), true));
    return '\ue007' + (formulas.length - 1) + '\ue008';
  });
  return marked
    .parse(held)
    .replace(/<a\b([^>]*)>([^]*?)<\/a>/g, (whole, attributes, label) => {
      if (/^ data-anchor=/.test(attributes)) return whole;
      const target = unesc(/\bhref="([^"]*)"/.exec(attributes)?.[1] ?? '');
      const own = /^(ref|doc):([^#]*)(#.*)?$/.exec(target);
      if (own) {
        const entry = own[1] === 'ref' ? catalog.find(own[2]) : catalog.names.get(own[2]);
        return entry ? link(entry.name + (own[3] || ''), label, entry.title || entry.name) : label;
      }
      return /^(?:https?:|mailto:|#)/.test(target) ? whole : label;
    })
    .replace(/<img\b[^>]*>/g, (image) => (/\bsrc="(?:https:|data:image\/)/.test(image) ? image : ''))
    .replace(/\ue007(\d+)\ue008/g, (_, n) => formulas[n]);
}

// Split Markdown at its main headings, so that each part can fold like the sections of a docstring.
function markdownSections(source, catalog) {
  const parts = [{ title: '', raw: '' }];
  for (const token of marked.lexer(source)) {
    if (token.type === 'heading' && token.depth <= 2) {
      const anchor = /data-anchor="([^"]*)"/.exec(token.text)?.[1];
      parts.push({ title: unesc(token.text.replace(/<[^>]*>|`|\*\*/g, '')).trim(), anchor, raw: '' });
    } else parts[parts.length - 1].raw += token.raw;
  }
  return parts.map(({ title, anchor, raw }) => ({ title, anchor: anchor || slug(title), html: markdown(raw, catalog) }));
}

// The label is HTML.
const link = (target, label, title) =>
  '<a href="#" data-ref-open="' + esc(target) + '" title="Open ' + esc(title) + '">' + label + '</a>';

module.exports = { esc, link, markdown, markdownSections, markedCode, math };
