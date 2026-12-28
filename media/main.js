/* global acquireVsCodeApi, DOMPurify */
(() => {
  const api = acquireVsCodeApi();
  const main = document.getElementById('main');
  const tabs = [...document.querySelectorAll('.shelf-nav [role="tab"]')];
  const newSearch = document.getElementById('new-search');
  const tools = [...document.querySelectorAll('.shelf-nav [data-go]')];
  for (const tool of tools) tool.addEventListener('click', () => api.postMessage({ type: tool.dataset.go }));
  const keys = { ArrowLeft: 'back', ArrowRight: 'forward', ArrowUp: 'parent' };
  document.addEventListener('keydown', (event) => {
    if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || !keys[event.key]) return;
    event.preventDefault();
    event.stopPropagation(); // Otherwise VS Code also moves back or forward in the editor.
    api.postMessage({ type: keys[event.key] });
  });
  const hints = { back: 'Back to ', forward: 'Forward to ', parent: 'Up to ' };
  const shortcuts = { back: ' (Alt+Left)', forward: ' (Alt+Right)', parent: ' (Alt+Up)' };
  function updateTools(data) {
    for (const tool of tools) {
      const target = data[tool.dataset.go];
      tool.disabled = !target;
      tool.title = target ? hints[tool.dataset.go] + target + shortcuts[tool.dataset.go] : '';
    }
  }
  newSearch.addEventListener('click', () => api.postMessage({ type: 'search' }));
  for (const tab of tabs) {
    tab.addEventListener('click', () => api.postMessage({ type: 'tab', tab: tab.dataset.tab }));
    tab.addEventListener('keydown', (event) => {
      let next;
      if (event.key === 'Home') next = tabs[0];
      else if (event.key === 'End') next = tabs[tabs.length - 1];
      else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') next = tabs.find((other) => other !== tab);
      if (next) {
        event.preventDefault();
        next.focus();
        next.click();
      }
    });
  }
  let currentName, currentId, lastBody, lastHover, lastParameter;
  const positions = new Map();
  DOMPurify.addHook('afterSanitizeAttributes', (node) => {
    if (node.nodeName === 'A' && /^https?:/.test(node.getAttribute('href')) && !node.title) node.title = 'Open ' + node.hostname + ' in your browser';
  });
  const clean = (html, images) =>
    DOMPurify.sanitize(html, { USE_PROFILES: { html: true, mathMl: true }, FORBID_TAGS: images === false ? ['img'] : [] });

  function button(label, action) {
    const control = document.createElement('button');
    control.textContent = label;
    control.dataset.refAction = action;
    return control;
  }

  function clearHighlight() {
    for (const kind of ['ref-active-param', 'ref-active-name'])
      for (const element of main.querySelectorAll('.' + kind)) element.classList.remove(kind);
  }

  function reveal(element, focus) {
    for (let section = element?.closest('details'); section; section = section.parentElement.closest('details')) section.open = true;
    if (!element) return;
    const { top, bottom } = element.getBoundingClientRect();
    if (top < 60 || bottom > innerHeight) element.scrollIntoView({ block: bottom - top < innerHeight / 2 ? 'center' : 'start' });
    if (focus) element.focus({ preventScroll: true });
  }

  function jumpToParameter(name, focus) {
    clearHighlight();
    const row = [...main.querySelectorAll('.ref-definition')].find((el) =>
      el.dataset.params.split(' ').includes(name)
    );
    // Not every argument has a description of its own. The signature and the text can still show it.
    const named = [...main.querySelectorAll('[data-param], [data-param-mention], .ref-signature [data-param-jump]')].filter(
      (el) => [el.dataset.param, el.dataset.paramMention, el.dataset.paramJump].includes(name)
    );
    for (const element of named) element.classList.add('ref-active-name');
    if (row) {
      row.classList.add('ref-active-param');
      reveal(row, focus);
      return;
    }
    // Pages about modules and classes also describe members that have no page of their own.
    const member = [...main.querySelectorAll('.ref-markdown strong > code')].find((el) => el.textContent.split('(')[0] === name);
    if (member) {
      const title = member.closest('p') || member;
      title.classList.add('ref-active-param');
      reveal(title, false);
      title.scrollIntoView({ block: 'start' });
      return;
    }
    // The paragraph that opens with the name usually explains it.
    const mentions = named.filter((el) => el.dataset.paramMention).map((el) => ({ el, text: el.closest('p, li, .ref-prose') }));
    const best = mentions.find(({ text }) => text?.textContent.trimStart().startsWith(name)) || mentions[0];
    // A docstring can be one long block. Then only the name is highlighted.
    const passage = best?.text?.textContent.length < 1500 ? best.text : best?.el;
    if (passage !== best?.el) passage.classList.add('ref-active-param');
    reveal(passage || named[0], false);
  }

  function jumpToHeading(anchor) {
    // Projects build the ids of their headings in slightly different ways.
    const plain = (id) => id.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
    const headings = [...main.querySelectorAll('[data-anchor]')];
    const heading = headings.find((el) => el.dataset.anchor === anchor) || headings.find((el) => plain(el.dataset.anchor) === plain(anchor));
    reveal(heading, false);
    heading?.scrollIntoView({ block: 'start' });
  }

  main.addEventListener('click', (event) => {
    const within = event.target.closest('a[href^="#"]');
    if (within) {
      event.preventDefault();
      if (!within.dataset.refOpen) jumpToHeading(decodeURIComponent(within.getAttribute('href').slice(1)));
    }
    const control = event.target.closest('button, a[data-ref-open]');
    if (!control || control.closest('#native-hover') || !main.contains(control)) return;
    if (control.dataset.paramJump) jumpToParameter(control.dataset.paramJump, true);
    else if (control.dataset.sectionJump) {
      const section = [...main.querySelectorAll('.ref-section')].find(
        (s) => s.dataset.section === control.dataset.sectionJump
      );
      if (section) {
        section.open = true;
        reveal(section.querySelector('summary'), true);
      }
    } else if (control.dataset.refOpen) {
      const [name, anchor] = control.dataset.refOpen.split('#');
      if (anchor && name === currentName) jumpToHeading(anchor);
      else api.postMessage({ type: 'open', name: control.dataset.refOpen });
    }
    else if (control.dataset.refAction === 'search') api.postMessage({ type: 'search' });
  });

  window.addEventListener('message', ({ data }) => {
    if (data.type !== 'noContent' && data.type !== 'update') return;
    for (const tab of tabs) {
      const active = tab.dataset.tab === data.tab;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      if (active) main.setAttribute('aria-labelledby', tab.id);
    }
    newSearch.hidden = data.tab !== 'search';
    updateTools(data);
    if (data.type === 'noContent') {
      if (lastBody === null) return;
      const empty = document.createElement('div'),
        title = document.createElement('strong'),
        hint = document.createElement('p');
      empty.className = 'ref-empty';
      title.textContent = 'Documentation';
      hint.textContent = 'Place the cursor on a symbol in a file or notebook cell.';
      empty.append(title, hint, button('Search Python Reference', 'search'));
      main.replaceChildren(empty);
      lastBody = null;
      currentName = currentId = lastHover = lastParameter = undefined;
      return;
    }
    const switched = currentId !== data.id;
    if (switched) {
      if (currentId !== undefined) positions.set(currentId, window.scrollY);
      if (positions.size > 100) positions.delete(positions.keys().next().value);
      currentId = data.id;
    }
    if (currentName !== data.reference || lastBody !== data.body) {
      main.innerHTML = clean(data.body, data.images);
      currentName = data.reference;
      lastBody = data.body;
      lastHover = lastParameter = undefined;
      window.scrollTo(0, 0);
    }
    // Late language-server updates must preserve the reader's scroll and expanded sections.
    if (data.parameter !== lastParameter) {
      lastParameter = data.parameter;
      if (data.parameter) jumpToParameter(data.parameter, false);
      else {
        clearHighlight();
        window.scrollTo(0, 0);
      }
    }
    if (switched && positions.has(data.id)) window.scrollTo(0, positions.get(data.id));
    else if (switched && data.anchor) jumpToHeading(data.anchor);
    if (!data.reference || lastHover === data.hover) return;
    main.querySelector('#native-hover')?.remove();
    lastHover = data.hover;
    if (data.hover) {
      const details = document.createElement('details'),
        summary = document.createElement('summary'),
        content = document.createElement('div');
      details.id = 'native-hover';
      summary.textContent = 'Editor hover';
      content.innerHTML = clean(data.hover, data.images);
      details.append(summary, content);
      main.append(details);
    }
  });
  api.postMessage({ type: 'ready' });
})();
