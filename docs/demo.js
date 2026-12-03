/* Browser demo: reads files with the File API and scores them locally with cmdbscore.js. */
(function () {
  'use strict';
  const C = window.CmdbScore;
  const DATA = window.CMDBSCORE_DATA;
  const $ = (id) => document.getElementById(id);
  const MAX_ROWS = 300;

  let files = [];
  let result = null;

  function el(tag, props, children) {
    const node = document.createElement(tag);
    if (props) for (const k of Object.keys(props)) {
      if (k === 'class') node.className = props[k];
      else if (k === 'text') node.textContent = props[k];
      else node.setAttribute(k, props[k]);
    }
    for (const child of children || []) node.appendChild(typeof child === 'string' ? document.createTextNode(child) : child);
    return node;
  }
  const tone = (s) => (s >= 80 ? 'good' : s >= 60 ? 'mid' : 'bad');
  const tc = (cls, text) => el('td', { class: cls, text: text });

  function status(message, isError) {
    const s = $('status');
    s.textContent = message;
    s.className = 'status' + (isError ? ' error' : '');
  }

  function today() { return new Date().toISOString().slice(0, 10); }

  function inventoryFor(cfg) { return C.buildInventory(files, cfg); }

  function renderFiles() {
    const body = $('files-table').querySelector('tbody');
    body.textContent = '';
    $('files-wrap').hidden = files.length === 0;
    let cfg = null;
    try { cfg = C.loadConfig($('config').value); } catch (e) { cfg = null; }
    files.forEach((f, i) => {
      let kind = '?', rows = '?';
      if (cfg) {
        try {
          const inv = C.buildInventory([f], cfg);
          kind = inv.has_relationships ? 'relationships' : 'configuration items';
          rows = String(inv.has_relationships ? inv.rels.length : inv.cis.length);
        } catch (e) { kind = 'unreadable'; }
      }
      const remove = el('button', { type: 'button', class: 'small', text: 'Remove', 'aria-label': 'Remove ' + f.name });
      remove.addEventListener('click', () => { files.splice(i, 1); refresh(); });
      body.appendChild(el('tr', null, [tc('', f.name), tc('', kind), tc('n', rows), el('td', null, [remove])]));
    });
  }

  function barCell(score) {
    const bar = el('div', { class: 'bar' }, [el('i')]);
    bar.firstChild.style.width = score.toFixed(1) + '%';
    bar.firstChild.style.background = 'var(--' + tone(score) + ')';
    return el('td', null, [bar]);
  }

  function renderResult() {
    const panel = $('results'), fpanel = $('failing-panel');
    panel.hidden = fpanel.hidden = result === null;
    if (result === null) return;
    const s = result.summary;
    const sum = $('summary');
    sum.textContent = '';
    sum.appendChild(el('div', null, [el('div', { class: 'big ' + tone(s.overall), text: s.overall.toFixed(1) }),
      el('div', { class: 'grade', text: 'out of 100, grade ' + s.grade })]));
    sum.appendChild(el('div', { class: 'facts' }, [
      s.ci_count + ' CIs in ' + s.class_count + ' classes', el('br'),
      s.relationship_count + ' relationships', el('br'),
      s.failing_cis + ' CIs with issues (' + s.issue_count + ' issues)', el('br'),
      'as of ' + result.as_of]));

    const w = $('warnings');
    w.hidden = result.warnings.length === 0;
    w.textContent = '';
    if (result.warnings.length) {
      w.appendChild(el('strong', { text: 'Notes' }));
      w.appendChild(el('ul', null, result.warnings.map((x) => el('li', { text: x }))));
    }

    const dim = $('dim-table').querySelector('tbody');
    dim.textContent = '';
    for (const d of result.dimensions) {
      dim.appendChild(el('tr', null, [tc('', d.label), tc('n', String(d.weight)), tc('n ' + tone(d.score), d.score.toFixed(1)),
        barCell(d.score), tc('n', String(d.items)), tc('n', String(d.failing))]));
    }
    const present = result.dimensions.map((d) => d.id);
    const head = $('class-table').querySelector('thead');
    head.textContent = '';
    head.appendChild(el('tr', null, [el('th', { text: 'Class' }), el('th', { class: 'n', text: 'CIs' }), el('th', { class: 'n', text: 'Overall' })]
      .concat(present.map((d) => el('th', { class: 'n', text: C.DIMENSION_LABELS[d] })))));
    const cb = $('class-table').querySelector('tbody');
    cb.textContent = '';
    for (const c of result.classes) {
      cb.appendChild(el('tr', null, [tc('', c.class), tc('n', String(c.ci_count)), tc('n ' + tone(c.overall), c.overall.toFixed(1))]
        .concat(present.map((d) => (d in c.scores ? tc('n ' + tone(c.scores[d]), c.scores[d].toFixed(1)) : tc('n', '-'))))));
    }

    const sel = $('f-dim');
    const keep = sel.value;
    sel.textContent = '';
    sel.appendChild(el('option', { value: '', text: 'All' }));
    for (const d of present) sel.appendChild(el('option', { value: d, text: C.DIMENSION_LABELS[d] }));
    sel.value = present.includes(keep) ? keep : '';
    renderFailing();
  }

  function renderFailing() {
    const dim = $('f-dim').value, sev = $('f-sev').value, text = $('f-text').value.trim().toLowerCase();
    const body = $('failing-table').querySelector('tbody');
    body.textContent = '';
    const rows = [];
    for (const item of result.failing) {
      const issues = item.issues.filter((i) => (!dim || i.dimension === dim) && (!sev || i.severity === sev) &&
        (!text || (item.name + ' ' + item.ci_id + ' ' + item.class + ' ' + i.message).toLowerCase().includes(text)));
      if (issues.length) rows.push([item, issues]);
    }
    $('f-count').textContent = rows.length + ' of ' + result.failing.length + ' items match' +
      (rows.length > MAX_ROWS ? '; showing the first ' + MAX_ROWS + '. The CSV download has everything.' : '.');
    for (const [item, issues] of rows.slice(0, MAX_ROWS)) {
      const cell = el('td', null, issues.map((i) => el('div', { class: 'issue' }, [
        el('span', { class: 'tag-pill sev-' + i.severity, text: i.dimension }), i.message])));
      body.appendChild(el('tr', null, [tc('n', item.score === null ? '-' : item.score.toFixed(1)),
        tc('', item.name || item.ci_id), tc('', item.class), cell]));
    }
  }

  function compute() {
    if (!files.length) { result = null; renderResult(); return; }
    try {
      const cfg = C.loadConfig($('config').value);
      if ($('csdm').checked) cfg.csdm.enabled = true;
      const inv = inventoryFor(cfg);
      result = C.score(inv, cfg, $('as-of').value || today());
      status(files.length + (files.length === 1 ? ' file' : ' files') + ' scored in your browser.', false);
    } catch (e) {
      result = null;
      status(e.message, true);
    }
    renderResult();
  }

  function refresh() { renderFiles(); compute(); }

  async function addFiles(list) {
    for (const f of Array.from(list)) {
      let text;
      try { text = await f.text(); } catch (e) { status('Could not read ' + f.name, true); continue; }
      files = files.filter((x) => x.name !== f.name);
      files.push({ name: f.name, text: text });
    }
    refresh();
  }

  function download(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type: type }));
    const a = el('a', { href: url, download: name });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const drop = $('drop');
  ['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', (e) => addFiles(e.dataTransfer.files));
  $('file-input').addEventListener('change', (e) => { addFiles(e.target.files); e.target.value = ''; });
  $('load-sample').addEventListener('click', () => {
    files = DATA.sample.files.map((f) => ({ name: f.name, text: f.text }));
    $('as-of').value = DATA.sample.as_of;
    refresh();
  });
  $('clear-all').addEventListener('click', () => { files = []; status('', false); refresh(); });
  ['as-of', 'csdm'].forEach((id) => $(id).addEventListener('change', compute));
  $('config').addEventListener('input', refresh);
  ['f-dim', 'f-sev'].forEach((id) => $(id).addEventListener('change', () => result && renderFailing()));
  $('f-text').addEventListener('input', () => result && renderFailing());
  $('dl-csv').addEventListener('click', () => result && download('cmdbscore-failing.csv', C.failingCsv(result), 'text/csv'));
  $('dl-json').addEventListener('click', () => result && download('cmdbscore.json', C.toJson(result), 'application/json'));
  $('dl-md').addEventListener('click', () => result && download('cmdbscore.md', C.toMarkdown(result), 'text/markdown'));

  $('as-of').value = today();
  if (location.hash === '#sample') $('load-sample').click();
})();
