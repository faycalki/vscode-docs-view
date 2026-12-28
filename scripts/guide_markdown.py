"""Turn the documentation formats used by Python projects into one Markdown dialect.

The output is GitHub-flavored Markdown with three additions that the extension renders:
<a href="ref:torch.nn.Linear"> opens an API page, <a href="doc:torch:notes/autograd#id"> opens
another guide, and formulas sit between private-use characters so that Markdown leaves them alone.
"""
import builtins
import html
import json
import posixpath
import re
import subprocess
import textwrap

BUILTINS = {name for name in dir(builtins) if name.islower()}
INLINE_MATH, DISPLAY_MATH = "\ue000{}\ue001", "\ue002{}\ue003"
ROLE = "\ue004{}\ue005{}\ue006"  # role, text
ADMONITIONS = {"note", "warning", "tip", "important", "caution", "danger", "hint", "attention", "error",
               "seealso", "admonition", "topic", "sidebar", "versionadded", "versionchanged", "deprecated",
               "deprecated-removed", "impl-detail",
               "versionremoved", "todo", "dropdown", "collapse"}
CODE = {"code-block", "code", "sourcecode", "testcode", "ipython", "ipython3", "code-tab", "prompt", "parsed-literal",
        "testoutput", "doctest", "code-cell", "jupyter-execute", "codediff", "raw-cell", "console"}
AUTODOC = {"autofunction", "autoclass", "automethod", "automodule", "autodata", "autoattribute", "autoexception",
           "autoproperty", "autosummary", "flax_module", "autodecorator", "autopydantic_model"}
DECLARATIONS = {"class", "function", "method", "attribute", "data", "exception", "classmethod", "staticmethod",
                "property", "decorator", "awaitablefunction", "awaitablemethod"}
DESCRIBED = {"option", "describe", "opcode", "pdbcommand", "monitoring-event", "envvar"}  # No symbols of an API
CARDS = {"customcarditem", "displayitem", "customcalloutitem", "galleryitem"}  # A title, a description and a link
DROPPED = {"contents", "role", "meta", "highlight", "testsetup", "testcleanup", "index", "minigallery",
           "inheritance-diagram", "only-html", "video", "currentmodule", "module", "mermaid",
           "tabularcolumns", "default-role", "graphviz", "bibliography", "footbibliography", "doxygengroup",
           "youtube", "include-raw", "rst-class", "devices", "properties",
           "sectionauthor", "moduleauthor", "codeauthor", "program", "audit-event", "audit-event-table", "tagged-block", "button-ref",
           "templatebasetoctree", "doxygenfunction", "doxygenclass", "doxygenstruct", "betastatus", "autoprogram"}
LUA = r"""
local function role(kind, text) return pandoc.RawInline('html', '\u{E004}' .. kind .. '\u{E005}' .. text .. '\u{E006}') end
function Code(el)
  if el.attributes.role then return role(el.attributes.role, el.text) end
end
function Math(el)
  if el.mathtype == 'InlineMath' then return pandoc.RawInline('html', '\u{E000}' .. el.text .. '\u{E001}') end
  return pandoc.RawInline('html', '\u{E002}' .. el.text .. '\u{E003}')
end
function DefinitionList(el)
  local out = {}
  for _, item in ipairs(el.content) do
    local body = {pandoc.Para({pandoc.Strong(item[1])})}
    for _, blocks in ipairs(item[2]) do for _, b in ipairs(blocks) do table.insert(body, b) end end
    table.insert(out, body)
  end
  return pandoc.BulletList(out)
end
function Div(el)
  if el.classes:includes('shelfnote') then
    return pandoc.BlockQuote(el.content)
  end
  return el.content
end
function Span(el) return el.content end
function Header(el) el.attr = pandoc.Attr() return el end
function CodeBlock(el) el.attr = pandoc.Attr('', {el.classes[1]}) return el end
function Figure(el) return el.content end
"""


def slug(text):
    """Match the heading ids that the extension generates."""
    return re.sub(r"[^\w]+", "-", re.sub(r"<[^>]+>|[\ue000-\ue006]", "", text).lower()).strip("-")


def indent_of(line):
    return len(line) - len(line.lstrip())


class Page:
    """What the converter needs to know about the page being converted."""

    def __init__(self, project, path, source):
        self.project = project
        self.path = path  # The path that identifies the page, without an extension.
        self.source = source  # The file itself, relative to the documentation root.
        self.module = ""
        self.scope = ""  # The class whose members are being described
        self.outline = False  # Leave the members of a class out, because each has a page
        self.mentions = {}
        self.details = {}
        self.calls = {}
        self.published = set()  # API entries whose docstrings the project's website shows on this page

    def mention(self, name, weight):
        self.mentions[name] = max(weight, self.mentions.get(name, 0))

    def reference(self, name, weight=2, exact=False):
        """Resolve a name the way Sphinx does, relative to the current module."""
        name = name.strip().lstrip("~.!").removesuffix("()")
        if not re.fullmatch(r"[\w.]+", name) or name in BUILTINS and not exact \
                and self.project.key != "python":
            return None
        if self.project.key == "python" and name.startswith("loop."):
            # The asyncio pages call every event loop this.
            found = next(filter(None, (self.project.find(f"asyncio.{kind}EventLoop{name[4:]}")
                                       for kind in ("Abstract", "Base", "Selector"))), None)
            if found:
                self.mention(found, weight)
            return found
        # A declaration belongs to the current module. Prose also uses the short names of popular modules.
        for prefix in (*((f"{self.module}.{self.scope}", f"{self.project.root}.{self.scope}") if self.scope and exact else ()),
                       self.module, self.project.root, *(() if exact else self.project.modules), ""):
            found = self.project.find(f"{prefix}.{name}" if prefix else name)
            if found:
                self.mention(found, weight)
                return found
        return None

    def symbol(self, name, label=None, weight=2):
        short = label or (name.strip("~!").split(".")[-1] if name.startswith("~") else name.lstrip("!"))
        found = self.reference(name, weight)
        code = f"<code>{html.escape(short, quote=False)}</code>"
        return f'<a href="ref:{found}">{code}</a>' if found else code

    def link(self, target, label=None):
        """Point a relative path at another bundled page, or at the project's repository."""
        target, _, anchor = target.partition("#")
        path = posixpath.normpath(posixpath.join(posixpath.dirname(self.source), target)) if target else self.source
        if target.startswith("/"):
            path = target.lstrip("/")
        page = self.project.locate(path)
        if page:
            title = label or self.project.titles.get(page) or page.split("/")[-1]
            return f'<a href="doc:{self.project.key}:{page}{"#" + anchor if anchor else ""}">{html.escape(title, quote=False)}</a>'
        return html.escape(label or target, quote=False)

    def label(self, target, label=None):
        """Resolve a Sphinx cross-reference label."""
        found = self.project.labels.get(target.lower()) or self.project.labels.get(slug(target))
        if not found:
            return html.escape(label or target.split(":")[-1], quote=False)
        page, title = found
        return (f'<a href="doc:{self.project.key}:{page}#{slug(title)}">'
                f"{html.escape(label or title or page, quote=False)}</a>")

    def image(self, target, alt=""):
        if not target or target.startswith("data:"):
            return ""
        if not re.match(r"https?:", target):
            path = posixpath.normpath(posixpath.join("" if target.startswith("/") else posixpath.dirname(self.source),
                                                     target.lstrip("/")))
            if path.startswith(".."):
                return ""
            target = self.project.raw + path
        if re.search(r"shields\.io|colab|badge|binder|favicon|studio-lab|logo", target, re.I):
            return ""
        return f'<img src="{html.escape(target)}" alt="{html.escape(alt)}">'


def roles(text, page):
    """Resolve the cross-reference roles that both reStructuredText and MyST use."""
    def replace(match):
        role, body = html.unescape(match[1]).split(":")[-1].lower(), match[2]
        explicit = re.fullmatch(r"(.*?)\s*<([^<>]+)>", body, re.S)
        label, target = (explicit[1], explicit[2]) if explicit else (None, body)
        if role == "math":
            return INLINE_MATH.format(body)
        if role == "doc":
            return page.link(target, label)
        if role in ("ref", "numref", "std"):
            return page.label(target, label)
        if role in ("class", "func", "meth", "mod", "attr", "obj", "data", "exc", "const", "paramref", "autolink",
                    "python", "any"):
            return page.symbol(target, label)
        if role in ("octicon", "cite", "fa", "fas", "fab", "bdg-primary", "hidden") or role.startswith("material-"):
            return "" if role != "hidden" else page.symbol(target, label)
        if role in ("issue", "pr", "user", "pull", "gh"):
            return html.escape(("#" if role != "user" else "@") + (label or target), quote=False)
        if role in ("pep", "rfc"):
            return html.escape(label or f"{role.upper()} {target.partition('#')[0]}", quote=False)
        if role in ("sub", "sup"):
            return f"<{role}>{html.escape(body, quote=False)}</{role}>"
        if role in ("abbr", "term", "download", "title", "strong", "emphasis", "guilabel", "pypi", "cve", "dfn",
                    "file", "program", "command", "mimetype", "mailheader", "manpage"):
            return html.escape(label or target, quote=False)
        return f"<code>{html.escape(label or body, quote=False)}</code>"
    return re.sub("\ue004([^\ue005]*)\ue005([^\ue006]*)\ue006", replace, text)


# reStructuredText ---------------------------------------------------------------------------------

DIRECTIVE = re.compile(r"^(\s*)\.\.\s+([\w:.-]+?)::(?:\s+(.*))?$")


def directive(lines, start, column):
    """Split the lines under a directive into its options and body."""
    end = start
    while end < len(lines) and (not lines[end].strip() or indent_of(lines[end]) > column):
        end += 1
    block = textwrap.dedent("\n".join(lines[start:end])).split("\n")
    options = {}
    while block and re.match(r":[\w-]+:(?:\s|$)", block[0]):  # Not a role, such as :func:`name`
        name, _, value = block.pop(0)[1:].partition(":")
        options[name] = value.strip()
    while block and not block[0].strip():
        block.pop(0)
    return options, block, end


def web_text(body):
    """Keep the words of raw HTML, without its layout, scripts and embedded players."""
    text = re.sub(r"<!--.*?-->|<(script|style|svg|iframe|video|head|button|select|canvas)\b.*?</\1\s*>", "", "\n".join(body), flags=re.S | re.I)
    text = re.sub(r"</?(?!(?:p|ul|ol|li|b|strong|i|em|code|pre|a|h[1-6]|table|thead|tbody|tr|td|th|br|sub|sup|blockquote|dl|dt|dd)\b)"
                  r"\w[^>]*>", "", text, flags=re.I)
    text = re.sub(r"<(\w+)\b[^>]*?(\s(?:href=\"https?:[^\"]*\"|colspan=\"?\d+\"?|rowspan=\"?\d+\"?))?[^>]*>", r"<\1\2>", text)
    words = re.sub(r"<[^>]*>|&\w+;", " ", text)
    return [line for line in text.split("\n") if line.strip()] if len(re.findall(r"\w{3,}", words)) > 3 else []


def card(options):
    """A card as one line: what it links to, and what that is about."""
    said = lambda name: " ".join(html.unescape(re.sub(r"<[^>]*>", "", options.get(name, ""))).split())
    title, about = said("header") or said("title"), said("card_description") or said("description")
    target = options.get("link") or options.get("button_link") or ""
    if not title:
        return []
    if re.match(r"https?:", target):
        title = f"`{title.replace('<', '').replace('>', '')} <{target}>`__"
    elif target:
        title = ROLE.format("doc", f"{title} <{re.sub(r'[.]html(?=#|$)', '', target)}>")
    return ["* " + title + (f": {about}" if about else "")]


def listed(names, page, weight=3):
    found = [(name, page.reference(name, weight, exact=True) or page.reference(name, weight)) for name in names]
    page.published |= {entry for _, entry in found if entry}
    return ["* " + ROLE.format("class", name) for name, entry in found if entry]


def rst_blocks(lines, page, depth=0):
    """Rewrite Sphinx directives into plain reStructuredText that pandoc understands."""
    out = []
    i = 0
    while i < len(lines):
        match = DIRECTIVE.match(lines[i])
        if not match or depth > 8:
            out.append(lines[i])
            i += 1
            continue
        column, name, argument = len(match[1]), match[2].lower(), (match[3] or "").strip()
        options, body, i = directive(lines, i + 1, column)
        made = rst_directive(name, argument, options, body, page, depth)
        if made is None:
            text = [f".. {match[2]}:: {argument}"] + [f"   :{k}: {v}" for k, v in options.items()]
            made = text + [""] + ["   " + line for line in body]
        out += [""] + [" " * column + line if line.strip() else "" for line in made] + [""]
    return out


def rst_directive(name, argument, options, body, page, depth):
    base = name.split(":")[-1]
    inner = lambda: rst_blocks(body, page, depth + 1)
    if name == "scipy-optimize:function":
        return rst_blocks(page.project.solver(options.get("impl", ""), argument).split("\n"), page, depth + 1)
    if base in ("currentmodule", "module", "py-module"):
        page.module = argument
        if page.reference(argument, 3) is None:
            page.module = argument
        return inner() if base == "module" else []
    if base == "toctree":
        entries = []
        for line in body:
            line = line.strip()
            titled = re.fullmatch(r"(.*?)\s*<([^<>]+)>", line)
            target = titled[2] if titled else line
            if not target or target in ("self", "genindex", "modindex", "search"):
                continue
            if re.match(r"https?:", target):
                entries.append(f"* `{titled[1] if titled else target} <{target}>`__")
            elif "*" not in target and page.project.locate(posixpath.normpath(posixpath.join(
                    "" if target.startswith("/") else posixpath.dirname(page.source), target.lstrip("/")))):
                entries.append("* " + ROLE.format("doc", line))
        return entries
    if base in AUTODOC:
        if base == "autosummary":
            return listed([line.split()[0] for line in body if line.strip() and not line.strip().startswith(":")], page)
        target = argument.split("(")[0]
        members = [m.strip() for m in options.get("members", "").split(",") if m.strip()]
        if base == "automodule":
            page.reference(target, 3)
            page.module = target if "currentmodule" not in options else page.module
            return listed([target, *(f"{target}.{m}" for m in members)], page)
        return listed([target, *(f"{target}.{m}" for m in members)], page) + [""] + inner()
    if base in DECLARATIONS and argument:
        calls = [argument]
        # Constants and node classes are often listed under each other without any arguments.
        plain_names = r"|[A-Za-z_][\w.]*$" if page.project.key in ("python", "numpy") and base in ("data", "class", "attribute") else ""
        while body and re.match(r"[\w.]+\(.*\)|" + re.escape(argument.split("(")[0]) + "$" + plain_names, body[0].strip()):
            calls.append(body.pop(0).strip())  # Other ways to call it
        name = argument.split("(")[0].split(":")[0].removeprefix("async ").strip()
        named = {call.split("(")[0].strip(): page.reference(call.split("(")[0].split(":")[0].strip(), 3, exact=True) for call in calls}
        found = named.get(argument.split("(")[0].strip()) or page.reference(name, 3, exact=True)
        if found and page.outline:
            return []
        text = inner_of(name, body, page, depth) if base in ("class", "exception") else inner()
        plain = "\n".join(text).strip()
        if found and base in ("class", "exception"):
            page.outline = True
            plain = "\n".join(inner_of(name, body, page, depth)).strip()
            page.outline = False
        # Short text still says more than no docstring at all.
        brief = page.project.key == "python" or found in page.project.index.silent
        if found and len(plain) > (12 if brief else 80):
            for symbol in {found, *filter(None, named.values())}:
                page.details[symbol] = (argument, plain)
                page.calls[symbol] = [call for call in calls if named.get(call.split("(")[0].strip()) in (symbol, None)] or calls
        return [line for call in calls for line in ("**" + ROLE.format("code", call) + "**", "")] + ["   " + line for line in text]
    if base in DESCRIBED and argument:
        return ["**" + ROLE.format("code", argument) + "**", "", *("   " + line for line in inner())]
    if base == "availability":
        return [f"*Availability:* {argument}", "", *inner()]
    if base in CODE:
        language = {"ipython": "python", "ipython3": "python", "testcode": "python", "code-cell": "python",
                    "doctest": "python", "jupyter-execute": "python"}.get(base, argument.split()[0] if argument else "")
        return [f".. code-block:: {language or 'text'}", ""] + ["   " + line for line in body] if body else []
    if base == "math":
        return None
    if base in ("image", "figure"):
        alt = options.get("alt") or " ".join(line.strip() for line in body)[:200]
        made = page.image(argument, alt)
        return ([ROLE.format("image", made)] if made else []) + [""] + (inner() if base == "figure" else [])
    if base == "csv-table" and options.get("file"):
        text = page.project.read(posixpath.normpath(posixpath.join(posixpath.dirname(page.source), options["file"])))
        return [f".. csv-table:: {argument}", *(f"   :{key}: {options[key]}" for key in ("header-rows", "widths")
                                                if options.get(key)), "",
                *("   " + line for line in text.lstrip("\ufeff").strip().split("\n"))] if text else []
    if base in ("include", "literalinclude", "includenodoc"):
        text = page.project.read(posixpath.normpath(posixpath.join(posixpath.dirname(page.source), argument)))
        if text is None:
            return []
        if base == "literalinclude":
            chosen = text.split("\n")
            if options.get("lines"):
                picked = []
                for part in options["lines"].split(","):
                    first, dash, last = part.strip().partition("-")
                    picked += chosen[int(first or 1) - 1:int(last) if last else (None if dash else int(first))]
                chosen = picked
            for option, keep_after in (("start-after", True), ("end-before", False)):
                at = next((n for n, line in enumerate(chosen) if options.get(option) and options[option] in line), None)
                if at is not None:
                    chosen = chosen[at + 1:] if keep_after else chosen[:at]
            language = options.get("language") or ("python" if argument.endswith(".py") else "text")
            return [f".. code-block:: {language}", ""] + ["   " + line for line in chosen[:400]]
        return rst_blocks(text.split("\n"), page, depth + 1) if argument.endswith((".rst", ".txt", ".inc")) else []
    if base in CARDS:
        return card(options)
    if base == "raw":
        kept = web_text(body) if argument.strip() == "html" else []
        return [".. raw:: html", "", *("   " + line for line in kept)] if kept else []
    if base == "plot":  # The code of a figure
        shown = [line for line in body if line.strip() and not line.startswith(":")]
        return [".. code-block:: python", ""] + ["   " + line for line in body] if shown else []
    if base in DROPPED:
        return []
    if base in ADMONITIONS:
        version = base.startswith(("version", "deprecated"))
        title = {"seealso": "See also", "versionadded": "Added in version", "versionchanged": "Changed in version",
                 "versionremoved": "Removed in version", "deprecated": "Deprecated since version",
                 "deprecated-removed": "Deprecated since version", "impl-detail": "CPython implementation detail"}.get(
                     base, base.capitalize())
        lead = argument
        if version:
            number, _, lead = argument.partition(" ")
            title += " " + number
            if base == "deprecated-removed":
                number, _, lead = lead.partition(" ")
                title += f", removed in version {number}"
        elif base in ("admonition", "topic", "sidebar", "dropdown", "collapse"):
            title, lead = argument or title, ""
        return [".. container:: shelfnote", "", f"   **{title}**", "", *(["   " + lead] if lead else []),
                *("   " + line for line in inner())]
    if base in ("tab", "tab-item", "grid-item-card", "card", "rubric", "tab-set-code", "group-tab"):
        title = re.sub(r":octicon:`[^`]*`", "", argument).strip()
        return ([f"**{title}**", ""] if title else []) + inner() + \
            (listed_link(options.get("link"), options.get("link-type"), page) if options.get("link") else [])
    if base in ("list-table", "csv-table", "table", "glossary", "epigraph", "math", "replace", "unicode", "date"):
        return None
    if base == "only" and argument.strip() in ("latex", "not html"):
        return []
    return inner()


def inner_of(name, body, page, depth):
    """Convert the text of a class, in which members can be named without it."""
    outer, page.scope = page.scope, name
    try:
        return rst_blocks(body, page, depth + 1)
    finally:
        page.scope = outer


def listed_link(target, kind, page):
    return ["", ROLE.format("ref" if kind == "ref" else "doc", target)] if not re.match(r"https?:", target) else []


def substitute(text, page):
    """Fill in |names|, which a page can define anywhere and which Sphinx knows for every page."""
    texts = {}
    for name, value in re.findall(r"^\.\. \|([^|\n]+)\| replace::[ \t]*(.*(?:\n[ \t]+\S.*)*)", text, re.M):
        texts[name] = " ".join(value.split())
    page.substitutions = texts = {**getattr(page, "substitutions", {}), **texts}  # Details lack the definitions.
    version = page.project.version
    known = {"version": version, "release": version, "today": "", "edit": "",
             "python_version_literal": f"``Python {version.rpartition('.')[0]}``", **texts}
    text = re.sub(r"^[ \t]*(?:\*\*|:)Date:?(?:\*\*|:):?[ \t]*\|today\|[ \t]*,?[ \t]*", "", text, flags=re.M)
    return re.sub(r"(?<!\.\. )(?<![\w`|])\|(\w+)\|(?!\w|`)", lambda m: known.get(m[1], m[0]) if m[1] in known else m[0], text)


def to_markdown(text, page, pandoc):
    return subprocess.run([pandoc, "-f", "rst", "-t", "gfm-tex_math_dollars", "--wrap=none",
                           "--lua-filter", page.project.lua], input=text, capture_output=True, text=True)


def from_rst(text, page, pandoc):
    text = re.sub(r"^[ \t]*\.\. _([^:\n]+|`[^`\n]+`):[ \t]*$", "", text, flags=re.M)  # Labels were collected before.
    # Badges and icons are the usual image substitutions. Pandoc handles the textual ones.
    for name in re.findall(r"^\.\. \|([^|\n]+)\| image::", text, re.M):
        text = re.sub(r"^\.\. \|" + re.escape(name) + r"\| image::.*(?:\n[ \t]+\S.*)*", "", text, flags=re.M)
        text = text.replace(f"|{name}|", "")
    text = substitute(text, page)
    text = re.sub(r"^[ \t]*\.\. [\w:]+:: (?:.*\\\n)+.*", lambda m: re.sub(r"\s*\\\n\s*", " ", m[0]), text, flags=re.M)
    # Indented doctests would otherwise become quotations.
    def doctest(match):
        before = text[:match.start()].rstrip().rpartition("\n")[2]
        start = match.start(1) - match.start()
        if re.match(r"\s*(?:\.\. [\w-]+::|:[\w-]+:)", before) or \
                indent_of(before) == len(match[1]) and before.endswith("::"):
            return match[0]
        # Text that is already part of a sample, after "::" or a directive for code, stays as it is.
        column = len(match[1])
        for line in reversed(text[:match.start()].split("\n")) if column else ():
            if line.strip() and indent_of(line) < column:
                column = indent_of(line)
                directive = re.match(r"\s*\.\. ([\w-]+)::", line)
                if directive[1] in CODE | {"plot", "math"} if directive else line.rstrip().endswith("::"):
                    return match[0]
                if not column:
                    break
        return match[0][:start] + match[1] + ".. code-block:: python\n\n" + textwrap.indent(match[0][start:], "   ")
    text = re.sub(r"(?:(?<=\n\n)|\A)(?:[ \t]*\n)*([ \t]*)>>> .*(?:\n[ \t]*\S.*)*", doctest, text)
    lines = rst_blocks(text.expandtabs(4).split("\n"), page)
    text = "\n".join(lines)
    # Pandoc only knows the standard roles, and its own role syntax would lose the names of others.
    # Each one becomes a placeholder of the same width, because tables depend on column positions.
    tokens = []

    def hold(match):
        tokens.append(match[0] if match[0][0] == "\ue004" else ROLE.format(match[1], match[2].replace("\n", " ")))
        return chr(0xF0000 + len(tokens) - 1).ljust(len(match[0]), "\uf8ff")
    text = re.sub("\ue004[^\ue006]*\ue006", hold, text)
    text = re.sub(r"(?<![`\w]):([A-Za-z][\w:+.-]*):`([^`]+)`", hold, text)
    result = to_markdown(text, page, pandoc)
    if result.returncode:  # Such as __bold__, which is a link without a target
        result = to_markdown(re.sub(r"(?<=[A-Za-z])__(?=[^\w`]|$)", r"\\_\\_", text, flags=re.M), page, pandoc)
    if result.returncode:
        print(f"  {page.project.key}:{page.path}: shown as plain text: {' '.join(result.stderr.split())[:200]}", flush=True)
    made = result.stdout if result.returncode == 0 else html.escape(text, quote=False)
    placeholder = re.compile("([\U000f0000-\U000ffffd])\uf8ff*")

    def restore(match):
        number = ord(match[1]) - 0xF0000
        return tokens[number] if number < len(tokens) else ""

    def as_code(match):
        # A role in a code sample is part of the sample.
        return re.sub("\ue004([^\ue005]*)\ue005([^\ue006]*)\ue006", r":\1:`\2`", placeholder.sub(restore, match[0]))
    made = re.sub(r"^[ \t>]*```.*?^[ \t>]*```", as_code, made, flags=re.S | re.M)
    for _ in range(3):  # One placeholder can sit inside another, such as a link title.
        made = placeholder.sub(restore, made)
    made = re.sub(r"\[((?:[^\[\]\n\\]|\\.)*)\]\(##SUBST##[^)\n]*\)", r"\1", made)  # Bars that name nothing
    made = re.sub("\ue004image\ue005([^\ue006]*)\ue006", r"\1", made)
    made = re.sub(r"(?<!!)\[([^\[\]\n]+)\]\((?!https?:|mailto:|#|<)([^()\s]+)\)", lambda m: page.link(
        re.sub(r"\.(?:html|ipynb|mdx?|rst)(?=#|$)", "", m[2]), "\ue00a").replace("\ue00a", m[1]), made)
    made = re.sub(r"(?<!!)\[([^\[\]\n]+)\]\(\)", lambda m: page.label(m[1]), made)  # Links to a label, such as name_
    return roles(made, page)


# Markdown -----------------------------------------------------------------------------------------

FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,}|:{3,})[ \t]*(.*)$")


def markdown_blocks(text, page, pandoc, depth=0):
    """Expand MyST directives, and hand everything outside code to the inline rules."""
    lines = text.split("\n")
    out, plain = [], []

    def flush():
        if plain:
            out.append(markdown_inline("\n".join(plain), page))
            plain.clear()
    i = 0
    while i < len(lines):
        match = FENCE.match(lines[i])
        info = match[3].strip() if match else ""
        if not match or match[2][0] == ":" and not info.startswith("{") or match[2][0] == "`" and "`" in info:
            plain.append(lines[i])
            i += 1
            continue
        flush()
        column, mark = match[1], match[2]
        end = i + 1
        closing = re.compile(r"^[ \t]*" + re.escape(mark[0]) + "{" + str(len(mark)) + r",}[ \t]*$")
        nested = 0
        while end < len(lines):
            if mark[0] == ":" and FENCE.match(lines[end]) and not closing.match(lines[end]) \
                    and FENCE.match(lines[end])[2] == mark:
                nested += 1
            elif closing.match(lines[end]):
                if not nested:
                    break
                nested -= 1
            end += 1
        body = [line[len(column):] if line.startswith(column) else line.lstrip() for line in lines[i + 1:end]]
        i = end + 1
        kind = re.match(r"\{([\w:.-]+)\}\s*(.*)$", info)
        if not kind:
            language = re.split(r"[\s{,]", info.strip("{} ."), maxsplit=1)[0]
            made = ["```" + language, *body, "```"] if any(line.strip() for line in body) else []
        else:
            made = myst_directive(kind[1].lower(), kind[2], body, page, pandoc, depth)
        out.append("\n".join(column + line if line.strip() else "" for line in made))
    flush()
    return "\n".join(out)


def myst_directive(name, argument, body, page, pandoc, depth):
    options = {}
    if body and body[0].strip() == "---":
        stop = next((n for n, line in enumerate(body[1:], 1) if line.strip() == "---"), 0)
        body = body[stop + 1:]
    while body and re.match(r":[\w-]+:(?:\s|$)", body[0]):
        key, _, value = body.pop(0)[1:].partition(":")
        options[key] = value.strip()
    base = name.split(":")[-1]
    inner = lambda: markdown_blocks("\n".join(body), page, pandoc, depth + 1).split("\n") if depth < 8 else body
    if name == "eval-rst":
        return from_rst("\n".join(body), page, pandoc).split("\n")
    if base in CODE:
        language = argument.split()[0] if argument and not argument.startswith("ipython") else "python"
        return ["", "```" + language, *body, "```", ""] if any(line.strip() for line in body) else []
    if base == "math":
        return ["", DISPLAY_MATH.format("\n".join(body or [argument]).strip()), ""]
    if base in ADMONITIONS:
        titled = base in ("admonition", "dropdown", "topic") and argument
        lead = [] if titled or not argument else [markdown_inline(argument, page)]
        title = argument if titled else {"seealso": "See also"}.get(base, base.capitalize())
        return ["", f"> **{title}**", ">", *("> " + line for line in lead + inner()), ""]
    if base in ("image", "figure"):
        made = page.image(argument, options.get("alt", ""))
        return ["", made, "", *(inner() if base == "figure" else [])]
    if base in ("tab-item", "card", "grid-item-card"):
        return ["", f"**{argument}**", "", *inner()]
    if base in ("toctree", "currentmodule", "module", "list-table", "csv-table", "glossary", "literalinclude",
                "include") or base in AUTODOC or base in DECLARATIONS:
        text = f".. {name}:: {argument}\n" + "".join(f"   :{k}: {v}\n" for k, v in options.items()) + "\n" + \
            textwrap.indent("\n".join(body), "   ")
        return ["", *from_rst(text, page, pandoc).split("\n"), ""]
    if base == "raw":
        return ["", *web_text(body), ""] if argument.strip() == "html" else []
    if base == "plot":
        return ["", "```python", *body, "```", ""] if any(line.strip() for line in body) else []
    if base in DROPPED:
        return []
    return ["", *inner(), ""]


def markdown_inline(text, page):
    """Apply the inline syntax of MyST, the Hugging Face doc-builder, spaCy and Doxygen."""
    kept = []

    def keep(value):
        kept.append(value)
        return f"\ue008{len(kept) - 1}\ue009"

    text = re.sub(r"<!--.*?-->|<(script|style|svg)\b.*?</\1>", "", text, flags=re.S)
    if page.project.key == "spacy":
        text = re.sub(r"\s*<Tag\s+variant=\"new\">([^<]*)</Tag>", r" (new in v\1)", text)
        text = re.sub(r"<[A-Z]\w+(?=[^>]*title=\"([^\"]+)\")(?:\s+[\w-]+(?:=(?:\"[^\"]*\"|\{(?:[^{}]|\{[^{}]*\})*\}))?)*\s*>",
                      r"\n**\1**\n", text)
        text = re.sub(r"</?[A-Z]\w+(?:\s+[\w-]+(?:=(?:\"[^\"]*\"|\{(?:[^{}]|\{[^{}]*\})*\}))?)*\s*/?>", "", text)
    text = re.sub(r"^\(([\w.:-]+)\)=\s*$", "", text, flags=re.M)
    text = re.sub(r"^%[^\n%{]*$", "", text, flags=re.M)
    # Hugging Face
    text = re.sub(r"^[ \t]*\[\[autodoc\]\][ \t]+(\S+)((?:\n[ \t]+-[ \t]+\S+)*)",
                  lambda m: keep(autodoc(m[1], re.findall(r"-\s+(\S+)", m[2]), page)), text, flags=re.M)
    text = re.sub(r"\[`([~!]?[\w.]+)(?:\(\))?`\](?!\()", lambda m: keep(page.symbol(m[1])), text)
    text = re.sub(r"<hfoption\s+id=\"([^\"]+)\"\s*>", r"\n**\1**\n", text)
    text = re.sub(r"<Youtube\s+id=\"([^\"]+)\"\s*/?>", r"[Watch the video](https://www.youtube.com/watch?v=\1)", text)
    text = re.sub(r"^(#+ .*?)\s*\[\[([\w.-]+)\]\]", lambda m: m[1] + " " + keep(f'<a data-anchor="{m[2]}"></a>'), text, flags=re.M)
    text = re.sub(r"^(#+ .*?)\s*\{(?:#|id=[\"']?)([\w.-]+)[^{}\n]*\}\s*$",
                  lambda m: m[1] + " " + keep(f'<a data-anchor="{m[2]}"></a>'), text, flags=re.M)
    text = re.sub(r"\[\[([\w.-]+)\]\]", "", text)
    # Math, before underscores and backslashes mean anything else
    text = re.sub(r"\\f\[(.+?)\\f\]", lambda m: "\n" + keep(DISPLAY_MATH.format(m[1].strip())) + "\n", text, flags=re.S)
    text = re.sub(r"\\f\$(.+?)\\f\$", lambda m: keep(INLINE_MATH.format(m[1])), text, flags=re.S)
    text = re.sub(r"\{math\}`([^`]+)`", lambda m: keep(INLINE_MATH.format(m[1])), text)
    # Roles, then code spans, so that nothing below touches code
    text = re.sub(r"(?<![\w`]):([a-z]\w*(?::\w+)?):`([^`]+)`", lambda m: keep(roles(ROLE.format(m[1], m[2].replace("\n", " ")), page)), text)
    text = re.sub(r"(?<!\w)\{([\w:.+-]+)\}`([^`]+)`", lambda m: keep(roles(ROLE.format(m[1], m[2].replace("\n", " ")), page)), text)
    text = re.sub(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)", lambda m: keep(m[0]), text, flags=re.S)
    text = re.sub(r"~~([^~\n]+)~~", lambda m: keep("<code>" + html.escape(m[1], quote=False) + "</code>"), text) \
        if page.project.key == "spacy" else text
    text = re.sub(r"\$\$(.+?)\$\$", lambda m: keep(DISPLAY_MATH.format(m[1].strip())), text, flags=re.S)
    if page.project.key != "catboost":  # Its intervals are written as \\(0, 1\\].
        text = re.sub(r"\\\\?\[(.+?)\\\\?\]", lambda m: keep(DISPLAY_MATH.format(m[1].strip())) if "\\" in m[1] or "=" in m[1] else m[0],
                      text, flags=re.S)
        text = re.sub(r"\\\\?\((.+?)\\\\?\)", lambda m: m[0] if re.fullmatch(r"[a-z]+(?:\.[a-z]+)+", m[1]) else
                      keep(INLINE_MATH.format(m[1].strip())), text)
    text = re.sub(r"(?<![\\\w$])\$(?=[^\s$\d]|\d+[^\d\s,.]|\d\$)([^$\n]*?[^\s\\$])\$(?![\w$])",
                  lambda m: keep(INLINE_MATH.format(m[1])), text)
    # Images and links
    text = re.sub(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?[^)]*\)", lambda m: keep(page.image(m[2], m[1])), text)
    text = re.sub(r"<img\b[^>]*?\bsrc=[{\"']+([^\"'}]+)[\"'}]+[^>]*>",
                  lambda m: keep(page.image(m[1], (re.search(r"alt=\"([^\"]*)", m[0]) or ["", ""])[1])), text)

    def link(match):
        label, target = match[1], match[2]
        if re.match(r"(?:https?|mailto):", target):
            return match[0]
        if target.startswith("#"):
            return f"[{label}]({target})"
        found = page.link(re.sub(r"\.(?:html|ipynb|mdx?|rst|markdown)(?=#|$)", "", target), "\ue00a")
        return found.replace("\ue00a", label)
    text = re.sub(r"\[([^\[\]]*(?:\[[^\]]*\][^\[\]]*)*)\]\(\s*<?([^)\s>]+)>?(?:\s+[^)]*)?\)", link, text)
    # Component tags carry layout. Their contents are the documentation.
    text = re.sub(r"<(Infobox|Accordion|Card|Project)\b[^>]*?title=\"([^\"]+)\"[^>]*>", r"\n**\2**\n", text)
    text = re.sub(r"</?(?:hfoptions?|Tip|Infobox|Accordion|Tag|Project|Card|CardGroup|Tabs?|TabItem|frameworkcontent|pt|tf|jax"
                  r"|PipelineTag\w*|Grid|Integration\w*|Readme|Features|FeatureGrid|Quickstart\w*|div|span|p|center|font"
                  r"|section|figure|figcaption|video|source|iframe|svg|path|style|script|doc-?\w*|a(?=\s+(?:class|id|name|target)=)"
                  r"|table class|small)\b[^>]*/?>", "", text)
    text = re.sub(r"^(?:import|export)\s+.*?from\s+'[^']+'\s*;?$", "", text, flags=re.M)
    text = re.sub(r"^(#+ .*?)\s*\{[:#]?[^{}\n]*\}\s*$", r"\1", text, flags=re.M)
    text = re.sub(r"^> ?\[!(\w+)\]", lambda m: f"> **{m[1].capitalize()}**\n>", text, flags=re.M)
    for _ in range(4):
        text = re.sub("\ue008(\\d+)\ue009", lambda m: kept[int(m[1])], text)
    return text


def autodoc(name, members, page):
    found = page.reference(name, 3)
    if not found:
        return ""
    page.published.add(found)
    entries = [found, *(f"{found}.{member}" for member in members if member not in ("all", "__call__"))]
    return "\n" + "\n".join("- " + page.symbol(entry, entry.split(".")[-1] if n else name, 3)
                            for n, entry in enumerate(entries)) + "\n"


# Structured API text ------------------------------------------------------------------------------

def row(names, body, kind=""):
    """Describe one parameter the way the extension marks up those from docstrings."""
    label = f"<strong>{names[0]}</strong>" + (f'<span class="ref-type">{kind}</span>' if kind else "")
    return (f'<dl class="ref-definition" tabindex="-1" data-params="{" ".join(names)}">\n<dt>{label}</dt>\n<dd>\n\n'
            f"{body.strip()}\n\n</dd>\n</dl>\n")


def cells(line):
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def structure(text):
    """Give hand-written API text the sections and parameter rows that the docstring pages have.

    spaCy lists parameters in tables, CatBoost under headings and Pillow in field lists.
    """
    # An example in a quotation becomes a section.
    def example(match):
        return "\n## Example\n\n" + re.sub(r"^> ?", "", match[2], flags=re.M).strip() + "\n"
    text = re.sub(r"^> #{2,5} (Examples?)[^\n]*\n((?:>.*\n?)*)", example, text, flags=re.M)

    def table(match):
        rows = [cells(line) for line in match[0].strip().split("\n")]
        if any(len(cell) != 2 for cell in rows) or not re.match(r"Name|Argument|Parameter", rows[0][0]):
            return match[0]
        params, returns = [], []
        for name, description in rows[2:]:
            kind = ""
            typed = re.search(r"\s*<code>((?:(?!<code>).)*)</code>\s*$", description)
            if typed:
                kind, description = f"<code>{typed[1]}</code>", description[:typed.start()]
            named = re.match(r"`([A-Za-z_]\w*)`(.*)$", name)
            special = re.match(r"\*\*([A-Z]+)\*\*$", name)
            if named:
                params.append(row([named[1]], description + named[2], kind))
            elif special:
                returns.append(f"## {special[1].capitalize()}\n\n{description} {kind}\n")
            elif "keyword-only" not in name:
                params.append(f"{name} {description}\n")
        nearest = re.findall(r"^#{2,3} (.+)$", text[:match.start()], re.M)
        own = nearest and re.match(r"Attributes|Parameters|Arguments|Settings", nearest[-1])
        head = [] if own or not params else ["## Parameters\n"]
        return "\n" + "\n".join(head + params + returns) + "\n"
    text = re.sub(r"^\|.*\|[ \t]*\n\|[ \t:|-]+\|[ \t]*\n(?:\|.*(?:\n|\Z))+", table, text, flags=re.M)

    # CatBoost: ### name, then #### Description
    def headed(match):
        parts = re.split(r"^### `?([A-Za-z_]\w*)`?[ \t]*(?:<a data-anchor.*)?$", match[2], flags=re.M)
        out = [match[1], parts[0]]
        for name, body in zip(parts[1::2], parts[2::2]):
            aliases = re.search(r"^_Alias(?:es)?:?_:?(.*)$", body, re.M)
            names = [name, *(re.findall(r"`(\w+)`", aliases[1]) if aliases else [])]
            body = re.sub(r"^#### Description\s*$", "", body, flags=re.M)
            out.append(row(names, re.sub(r"^#{4,} (.+)$", r"**\1**", body, flags=re.M)))
        return "\n".join(out) + "\n"
    text = re.sub(r"^(## Parameters[^\n]*)\n(.*?)(?=^## |\Z)", headed, text, flags=re.S | re.M)
    text = re.sub(r"^## Type of return value.*$", "## Returns", text, flags=re.M)
    text = re.sub(r"^## (?:Usage examples?)\b.*$", "## Examples", text, flags=re.M)
    text = re.sub(r"\A\s*```python\nclass \w+\(.*?\n```\n", "", text, flags=re.S)
    text = re.sub(r"^## Purpose.*\n+", "", text, flags=re.M)

    # Python: - name - The name of the program
    def described(match):
        return "\n" + "\n".join(row(re.split(r"\W+or\W+|\W+", re.sub("<[^>]*>", "", name)), body) for name, body in re.findall(
            r"^- ((?:<a [^>]*>)?[*`]*\w+(?: or \w+)?[*`]*(?:</a>)?) - (.*)$", match[0], re.M)) + "\n"
    text = re.sub(r"(?:^- (?:<a [^>]*>)?[*`]*\w+(?: or \w+)?[*`]*(?:</a>)? - .*\n+(?!  )){3,}", described, text, flags=re.M)

    # Pillow: - **param name**
    fields, kinds, returns = [], {}, []

    def field(match):
        role, _, name = match[1].partition(" ")
        body = textwrap.dedent(match[2]).strip()
        name = name.split(" ")[-1].lstrip("*").replace("\\", "")
        if role in ("param", "parameter", "arg", "keyword", "key"):
            fields.append((name, body))
        elif role == "type":
            kinds[name] = body
        elif role in ("return", "returns", "rtype"):
            returns.append(f"## Returns\n\n{body}\n" if not returns else f"\n{body}\n")
        else:
            returns.append(f"## Raises\n\n**{name}** {body}\n")
        return "\0"
    text = re.sub(r"^- \*\*((?:param|parameter|arg|keyword|key|type|returns?|rtype|raises?|exception)\b[^*\n]*)\*\*[ \t]*\n"
                  r"((?:[ \t]*\n|[ \t]+.*(?:\n|\Z))*)", field, text, flags=re.M)
    listing = ["## Parameters\n", *(row([name], body, kinds.get(name, "")) for name, body in fields)] if fields else []
    text = text.replace("\0", "\n" + "\n".join(listing + returns) + "\n", 1).replace("\0", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# Containers ---------------------------------------------------------------------------------------

def from_notebook(text, rst=False):
    book = json.loads(text)
    out = []
    if rst:  # The seaborn notebooks hold reStructuredText.
        for cell in book["cells"]:
            source = "".join(cell["source"])
            if cell["cell_type"] != "code":
                out.append(source)
            elif source.strip() and "hide" not in cell.get("metadata", {}).get("tags", []):
                out.append(".. code-block:: python\n\n" + textwrap.indent(source, "   "))
        return "\n\n".join(out)
    for cell in book.get("cells", []):
        source = "".join(cell.get("source", []))
        if cell["cell_type"] == "markdown":
            out.append(source)
        elif cell["cell_type"] == "code" and source.strip():
            if re.search(r"Licensed under the Apache License|@title .*[Ll]icen[sc]e", source):
                continue
            magic = source.lstrip().startswith(("!", "%%bash", "%%sh"))
            out.append(f"```{'bash' if magic else 'python'}\n{source}\n```")
            shown = []
            for output in cell.get("outputs", []):
                data = output.get("text") or output.get("data", {}).get("text/plain") or []
                shown += "".join(data).split("\n")
            shown = [line[:200] for line in shown if "\x1b" not in line and "\r" not in line]
            if any(line.strip() for line in shown) and len(shown) <= 40:
                out.append("```text\n" + "\n".join(shown).strip("\n") + "\n```")
    return "\n\n".join(out)


def from_gallery(text):
    """Read a Sphinx-Gallery script as the reStructuredText page it becomes."""
    head = re.match(r"\s*(?:#[^\n]*\n)*\s*[rR]?(\"\"\"|''')(.*?)\1", text, re.S)
    if not head:
        return None
    out = [head[2].strip(), ""]
    code = []

    def flush():
        while code and not code[0].strip():
            code.pop(0)
        if any(line.strip() for line in code):
            last = next((n for n in range(len(out) - 1, -1, -1) if out[n].strip()), 0)
            out[last] = re.sub(r"(?<=\w)::\s*$", ":", out[last])  # The code is a cell of its own.
            out.extend([".. code-block:: python", "", *("   " + line for line in code), ""])
        code.clear()
    lines = text[head.end():].split("\n")
    i = 0
    while i < len(lines):
        opening = re.match(r"#{20,}\s*$|#\s*%%\s*(.*)$", lines[i])
        if not opening:
            if not re.match(r"#\s*sphinx_gallery", lines[i]):
                code.append(lines[i])
            i += 1
            continue
        flush()
        if opening[1]:
            out += [opening[1], "-" * len(opening[1]), ""]
        i += 1
        while i < len(lines) and lines[i].startswith("#") and not re.match(r"#{20,}\s*$|#\s*%%", lines[i]):
            out.append(re.sub(r"^# ?", "", lines[i]))
            i += 1
        out.append("")
    flush()
    return "\n".join(out)


def code_mentions(markdown, page):
    """Connect tutorials to the functions that their code calls."""
    imported = {}
    for block in re.findall(r"^[ \t>]*``` ?(?:python3?|py|ipython3?)?\n(.*?)^[ \t>]*```", markdown, re.S | re.M):
        for module, names in re.findall(r"^\s*(?:>>> )?from\s+([\w.]+)\s+import\s+\(?([\w ,\n]+)", block, re.M):
            for item in names.split(","):
                parts = item.split()
                if parts:
                    imported[parts[-1]] = f"{module}.{parts[0]}"
        for module, alias in re.findall(r"^\s*(?:>>> )?import\s+([\w.]+)(?:\s+as\s+(\w+))?", block, re.M):
            imported[alias or module.split(".")[0]] = module if alias else module.split(".")[0]
        for name in set(re.findall(r"(?<![\w.])([A-Za-z_]\w*(?:\.\w+)*)\s*\(", block)):
            head, dot, rest = name.partition(".")
            if head in imported:
                found = page.project.find(imported[head] + dot + rest)
                if found:
                    page.mention(found, 1)
