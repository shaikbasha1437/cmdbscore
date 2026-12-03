/* cmdbscore in the browser. This is a line-by-line port of the Python scoring code
 * (src/cmdbscore/*.py); tests/test_demo.py runs both on the sample and checks that they agree.
 * Nothing here touches the network. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./data.js'));
  else root.CmdbScore = factory(root.CMDBSCORE_DATA);
})(typeof self !== 'undefined' ? self : this, function (DATA) {
  'use strict';

  const DIMENSIONS = ['completeness', 'duplicates', 'staleness', 'orphans', 'correctness', 'csdm'];
  const DIMENSION_LABELS = {
    completeness: 'Completeness', duplicates: 'Duplicates', staleness: 'Staleness',
    orphans: 'Orphans', correctness: 'Correctness', csdm: 'CSDM alignment',
  };
  const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 };
  const VERSION = DATA.version;
  const CODES = DATA.codes;

  const clone = (x) => JSON.parse(JSON.stringify(x));
  const defaultConfig = () => clone(DATA.defaults);
  const isPlain = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);

  function mergeConfig(base, override) {
    const result = clone(base);
    for (const key of Object.keys(override)) {
      const value = override[key];
      if (isPlain(value) && isPlain(result[key])) result[key] = mergeConfig(result[key], value);
      else result[key] = clone(value);
    }
    return result;
  }

  function validateConfig(cfg, defaults) {
    defaults = defaults || defaultConfig();
    const unknown = Object.keys(cfg).filter((k) => !(k in defaults)).sort();
    if (unknown.length) throw new Error('unknown configuration key(s): ' + unknown.join(', '));
    for (const name of Object.keys(cfg.weights)) {
      if (!DIMENSIONS.includes(name)) throw new Error("weights: unknown dimension '" + name + "'");
      const w = cfg.weights[name];
      if (typeof w !== 'number' || w < 0) throw new Error('weights.' + name + ' must be a number of at least 0');
    }
    const t = cfg.duplicates.fuzzy_threshold;
    if (typeof t !== 'number' || !(t > 0 && t <= 1)) throw new Error('duplicates.fuzzy_threshold must be above 0 and at most 1');
    const validRules = ['serial_number', 'mac_address', 'name_domain', 'fuzzy_name'];
    const bad = cfg.duplicates.rules.filter((r) => !validRules.includes(r));
    if (bad.length) throw new Error('duplicates.rules: unknown rule(s) ' + bad.join(', '));
    if (!isPlain(cfg.staleness.days) || !('default' in cfg.staleness.days)) throw new Error("staleness.days must be a mapping with a 'default' entry");
    if (!isPlain(cfg.completeness.classes) || !('default' in cfg.completeness.classes)) throw new Error("completeness.classes must be a mapping with a 'default' entry");
    if (!isPlain(cfg.columns)) throw new Error('columns must be a mapping of field name to column name');
  }

  function loadConfig(text) {
    const defaults = defaultConfig();
    if (!text || !text.trim()) return defaults;
    let data;
    try { data = JSON.parse(text); } catch (e) { throw new Error('config is not valid JSON: ' + e.message); }
    if (!isPlain(data)) throw new Error('config must be a JSON object');
    const merged = mergeConfig(defaults, data);
    validateConfig(merged, defaults);
    return merged;
  }

  // ---------------------------------------------------------------- loading

  function normKey(key) {
    return String(key).trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  }

  function cellValue(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'boolean') return value ? 'true' : 'false';
    if (typeof value === 'number') return Number.isInteger(value) ? String(value) : String(value);
    if (typeof value === 'string') return value.trim();
    if (isPlain(value)) {
      const inner = cellValue(value.value);
      return inner ? inner : cellValue(value.display_value);
    }
    return '';
  }

  function csvCells(text) {
    const START = 0, IN_FIELD = 1, IN_QUOTED = 2, QUOTE_IN_QUOTED = 3;
    const records = [];
    let row = [], field = '', state = START;
    const endField = () => { row.push(field); field = ''; state = START; };
    const endRecord = () => { endField(); records.push(row); row = []; };
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (state === IN_QUOTED) {
        if (c === '"') state = QUOTE_IN_QUOTED; else field += c;
      } else if (state === QUOTE_IN_QUOTED) {
        if (c === '"') { field += '"'; state = IN_QUOTED; }
        else if (c === ',') endField();
        else if (c === '\n' || c === '\r') { if (c === '\r' && text[i + 1] === '\n') i++; endRecord(); }
        else { field += c; state = IN_FIELD; }
      } else {
        if (c === ',') endField();
        else if (c === '\n' || c === '\r') {
          if (c === '\r' && text[i + 1] === '\n') i++;
          if (row.length === 0 && field === '' && state === START) records.push([]);
          else endRecord();
        } else if (c === '"' && state === START) state = IN_QUOTED;
        else { field += c; state = IN_FIELD; }
      }
    }
    if (!(row.length === 0 && field === '' && state === START)) endRecord();
    return records;
  }

  function parseCsv(text) {
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    let header = null;
    const rows = [];
    for (const cells of csvCells(text)) {
      if (!cells.some((c) => c.trim() !== '')) continue;
      if (header === null) { header = cells.map(normKey); continue; }
      const row = Object.create(null);
      header.forEach((key, i) => {
        if (key && !(key in row)) row[key] = i < cells.length ? cells[i].trim() : '';
      });
      rows.push(row);
    }
    return rows;
  }

  const LIST_KEYS = ['result', 'records', 'items', 'data', 'rows'];

  function parseJsonRecords(text) {
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    let data;
    try { data = JSON.parse(text); } catch (e) { throw new Error('not valid JSON: ' + e.message); }
    if (isPlain(data)) {
      const key = LIST_KEYS.find((k) => Array.isArray(data[k]));
      if (key === undefined) throw new Error('JSON object has no list under result, records, items, data or rows');
      data = data[key];
    }
    if (!Array.isArray(data)) throw new Error('JSON must be a list of objects');
    const rows = [];
    for (const item of data) {
      if (!isPlain(item)) throw new Error('JSON list must contain objects only');
      const row = Object.create(null);
      for (const key of Object.keys(item)) {
        const nk = normKey(key);
        if (nk && !(nk in row)) row[nk] = cellValue(item[key]);
      }
      if (Object.values(row).some((v) => v)) rows.push(row);
    }
    return rows;
  }

  function parseTable(name, text) {
    const lower = name.toLowerCase();
    if (lower.endsWith('.json')) return parseJsonRecords(text);
    if (lower.endsWith('.csv')) return parseCsv(text);
    const first = text.replace(/^[\ufeff \r\n\t]+/, '').charAt(0);
    return first === '[' || first === '{' ? parseJsonRecords(text) : parseCsv(text);
  }

  const baseName = (name) => name.split(/[\\/]/).pop();
  function stemOf(name) {
    const base = baseName(name);
    const dot = base.lastIndexOf('.');
    return dot > 0 ? base.slice(0, dot) : base;
  }

  function buildInventory(files, cfg) {
    const rc = cfg.relationship_columns;
    const parentCol = normKey(rc.parent), childCol = normKey(rc.child), typeCol = normKey(rc.type);
    const colmap = {};
    for (const k of Object.keys(cfg.columns)) colmap[k] = normKey(cfg.columns[k]);
    const col = (field) => (Object.prototype.hasOwnProperty.call(colmap, field) ? colmap[field] : normKey(field));

    const warnings = [], cis = [], rels = [];
    const columns = new Map();
    const seenIds = new Set();
    let hasRel = false;

    for (const entry of files) {
      const base = baseName(entry.name);
      let rows;
      try { rows = parseTable(entry.name, entry.text); } catch (e) { throw new Error(base + ': ' + e.message); }
      const colSet = new Set();
      for (const row of rows) for (const k of Object.keys(row)) colSet.add(k);
      let kind = entry.kind;
      if (!kind) {
        const isRel = stemOf(entry.name).toLowerCase().startsWith('cmdb_rel') ||
          (colSet.has(parentCol) && colSet.has(childCol) && !colSet.has(col('name')));
        kind = isRel ? 'rel' : 'ci';
      }
      if (kind === 'rel') {
        hasRel = true;
        for (const row of rows) {
          rels.push({ parent: row[parentCol] || '', child: row[childCol] || '', type: row[typeCol] || '' });
        }
        continue;
      }
      const stem = stemOf(entry.name);
      let number = 0;
      for (const row of rows) {
        number++;
        const cls = row[col('sys_class_name')] || stem;
        const cid = row[col('sys_id')] || '';
        const cname = row[col('name')] || '';
        if (cid) {
          if (seenIds.has(cid)) {
            warnings.push("Duplicate sys_id '" + cid + "' in " + base + '; kept the first record');
            continue;
          }
          seenIds.add(cid);
        }
        const key = cid || cname || base + '#' + number;
        cis.push({ idx: cis.length, id: key, name: cname || key, cls: cls, row: row });
        const lc = cls.toLowerCase();
        if (!columns.has(lc)) columns.set(lc, new Set());
        for (const c of colSet) columns.get(lc).add(c);
      }
    }
    const columnsOut = new Map();
    for (const [k, v] of columns) columnsOut.set(k, Array.from(v));
    return { cis: cis, rels: rels, has_relationships: hasRel, warnings: warnings, columns: columnsOut };
  }

  // ------------------------------------------------------------- validators

  const RE_IPV4 = /^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$/;
  const RE_HEX_GROUP = /^[0-9a-fA-F]{1,4}$/;
  const RE_MAC_COLON = /^[0-9a-f]{2}([:-])[0-9a-f]{2}(\1[0-9a-f]{2}){4}$/;
  const RE_MAC_DOT = /^[0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4}$/;
  const RE_MAC_BARE = /^[0-9a-f]{12}$/;
  const RE_TS = /^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[ T]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?)?(?:Z|[+-]00:?00)?$/;

  function isPlaceholder(value, known) {
    const v = value.trim().toLowerCase();
    if (!v) return false;
    if (known.has(v)) return true;
    return new Set(Array.from(v)).size === 1;
  }

  function parseIpv4(text) {
    const m = RE_IPV4.exec(text);
    if (!m) return null;
    const out = [];
    for (let i = 1; i <= 4; i++) {
      const part = m[i];
      if (part.length > 1 && part[0] === '0') return null;
      const n = parseInt(part, 10);
      if (n > 255) return null;
      out.push(n);
    }
    return out;
  }

  function ipv4Usable(o) {
    const a = o[0], b = o[1];
    if (a === 0 || a === 127 || a >= 224) return false;
    return !(a === 169 && b === 254);
  }

  function ipv6Usable(text) {
    if (text.split('::').length - 1 > 1 || text.includes(':::')) return null;
    const at = text.indexOf('::');
    const sep = at >= 0;
    const head = sep ? text.slice(0, at) : text;
    const tail = sep ? text.slice(at + 2) : '';
    const hg = head ? head.split(':') : [];
    const tg = tail ? tail.split(':') : [];
    if (!sep && !head) return null;
    const groups = hg.concat(tg);
    let count = 0;
    for (let i = 0; i < groups.length; i++) {
      const g = groups[i];
      if (g.includes('.')) {
        const inTail = !sep || i >= hg.length;
        if (i !== groups.length - 1 || !inTail || parseIpv4(g) === null) return null;
        count += 2;
      } else if (RE_HEX_GROUP.test(g)) count += 1;
      else return null;
    }
    if (sep) { if (count > 7) return null; } else if (count !== 8) return null;
    if (sep && hg.length === 0) {
      if (tg.length === 0) return false;
      return !(tg.length === 1 && !tg[0].includes('.') && parseInt(tg[0], 16) === 1);
    }
    const first = hg[0].includes('.') ? 0 : parseInt(hg[0], 16);
    if ((first & 0xffc0) === 0xfe80 || (first >> 8) === 0xff) return false;
    return true;
  }

  function ipProblem(value) {
    const octets = parseIpv4(value);
    if (octets !== null) return ipv4Usable(octets) ? null : 'not a usable host address';
    const usable = ipv6Usable(value);
    if (usable === null) return 'not a valid IPv4 or IPv6 address';
    return usable ? null : 'not a usable host address';
  }

  function normalizeMac(value) {
    const v = value.trim().toLowerCase();
    if (RE_MAC_COLON.test(v)) return v.replace(/[:-]/g, '');
    if (RE_MAC_DOT.test(v)) return v.replace(/\./g, '');
    if (RE_MAC_BARE.test(v)) return v;
    return null;
  }

  function macProblem(value) {
    const hexed = normalizeMac(value);
    if (hexed === null) return 'not a valid MAC address';
    if (hexed === '0'.repeat(12) || hexed === 'f'.repeat(12)) return 'all zeros or all ones';
    if (parseInt(hexed[1], 16) & 1) return 'multicast address';
    return null;
  }

  const formatMac = (hexed) => hexed.match(/.{2}/g).join(':');

  function parseTimestamp(value) {
    const m = RE_TS.exec(value.trim());
    if (!m) return null;
    const y = +m[1], mo = +m[2], d = +m[3], h = +(m[4] || 0), mi = +(m[5] || 0), s = +(m[6] || 0);
    if (y < 1970) return null;
    const ms = Date.UTC(y, mo - 1, d, h, mi, s);
    const dt = new Date(ms);
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d ||
        dt.getUTCHours() !== h || dt.getUTCMinutes() !== mi || dt.getUTCSeconds() !== s) return null;
    return Math.floor(ms / 1000);
  }

  function parseAsOf(value) {
    const secs = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value) ? parseTimestamp(value) : null;
    if (secs === null) throw new Error('as-of date must look like YYYY-MM-DD, got ' + JSON.stringify(value));
    return secs + 86400;
  }

  function levenshtein(a, b) {
    if (a === b) return 0;
    if (a.length < b.length) { const t = a; a = b; b = t; }
    let previous = [];
    for (let j = 0; j <= b.length; j++) previous.push(j);
    for (let i = 1; i <= a.length; i++) {
      const current = [i];
      for (let j = 1; j <= b.length; j++) {
        current.push(Math.min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a[i - 1] !== b[j - 1] ? 1 : 0)));
      }
      previous = current;
    }
    return previous[previous.length - 1];
  }

  // ---------------------------------------------------------------- scoring

  const r1 = (x) => Math.floor(x * 10 + 0.5) / 10;
  function grade(score) {
    if (score >= 90) return 'A';
    if (score >= 80) return 'B';
    if (score >= 70) return 'C';
    if (score >= 60) return 'D';
    return 'F';
  }
  const lowerMap = (obj) => {
    const m = new Map();
    for (const k of Object.keys(obj)) m.set(String(k).trim().toLowerCase(), obj[k]);
    return m;
  };
  function peersText(names) {
    const shown = names.slice(0, 3).map((n) => "'" + n + "'").join(', ');
    const rest = names.length - 3;
    return rest <= 0 ? shown : shown + ' and ' + rest + ' more';
  }
  const numText = (x) => String(x);
  const unique = (list) => Array.from(new Set(list));

  function makeUnion(n) {
    const parent = Array.from({ length: n }, (_, i) => i);
    const find = (x) => { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
    const union = (a, b) => {
      const ra = find(a), rb = find(b);
      if (ra !== rb) { if (ra < rb) parent[rb] = ra; else parent[ra] = rb; }
    };
    return { find: find, union: union };
  }

  function score(inventory, cfg, asOf) {
    const cis = inventory.cis;
    if (!cis.length) throw new Error('no configuration items were found in the input');
    const asOfEnd = parseAsOf(asOf);
    const colmap = {};
    for (const k of Object.keys(cfg.columns)) colmap[k] = normKey(cfg.columns[k]);
    const colOf = (field) => (Object.prototype.hasOwnProperty.call(colmap, field) ? colmap[field] : normKey(field));
    const issues = [];
    const items = {};
    for (const d of DIMENSIONS) items[d] = [];
    const values = cis.map(() => ({}));
    const warnings = inventory.warnings.slice();
    const active = {};
    for (const d of DIMENSIONS) active[d] = false;
    const idIndex = new Map(), nameIndex = new Map();
    for (const ci of cis) {
      if (!idIndex.has(ci.id)) idIndex.set(ci.id, ci.idx);
      const ln = ci.name.toLowerCase();
      if (!nameIndex.has(ln)) nameIndex.set(ln, ci.idx);
    }
    const validRels = [];

    const get = (ci, field) => ci.row[colOf(field)] || '';
    function addIssue(code, message, ci, extra) {
      const info = CODES[code];
      const issue = {
        idx: ci ? ci.idx : -1,
        subject_type: ci ? 'ci' : 'relationship',
        ci_id: ci ? ci.id : '',
        name: ci ? ci.name : '',
        class: ci ? ci.cls : '',
        dimension: info.dimension,
        severity: info.severity,
        code: code,
        message: message,
      };
      if (extra) Object.assign(issue, extra);
      issues.push(issue);
    }
    function resolve(ref) {
      if (!ref) return null;
      if (idIndex.has(ref)) return idIndex.get(ref);
      const v = nameIndex.get(ref.toLowerCase());
      return v === undefined ? null : v;
    }
    function push(dim, ci, value) {
      items[dim].push([ci.cls, value]);
      values[ci.idx][dim] = value;
    }

    // completeness
    {
      const ccfg = cfg.completeness;
      const classes = lowerMap(ccfg.classes);
      const wReq = ccfg.weights.required, wRec = ccfg.weights.recommended;
      const warned = new Set();
      for (const ci of cis) {
        const spec = classes.get(ci.cls.toLowerCase()) || classes.get('default');
        const required = unique(spec.required || []);
        const recommended = unique(spec.recommended || []).filter((f) => !required.includes(f));
        let total = 0, filled = 0;
        const checks = required.map((f) => [f, wReq, 'missing_required'])
          .concat(recommended.map((f) => [f, wRec, 'missing_recommended']));
        for (const [field, weight, code] of checks) {
          total += weight;
          if (get(ci, field)) { filled += weight; continue; }
          const column = colOf(field);
          const label = code === 'missing_required' ? 'Required' : 'Recommended';
          addIssue(code, label + " field '" + field + "' is empty", ci, { field: field });
          const seen = inventory.columns.get(ci.cls.toLowerCase()) || [];
          if (!seen.includes(column)) {
            const marker = ci.cls.toLowerCase() + '|' + field;
            if (!warned.has(marker)) {
              warned.add(marker);
              warnings.push("No column for '" + field + "' (looked for '" + column + "') in class '" + ci.cls + "'; it is counted as empty");
            }
          }
        }
        push('completeness', ci, total === 0 ? 1.0 : filled / total);
      }
      active.completeness = cis.length > 0;
    }

    // duplicates
    {
      const dcfg = cfg.duplicates;
      const rules = dcfg.rules;
      const knownSerials = new Set(cfg.correctness.placeholder_serials);
      const placeholderNames = new Set(cfg.correctness.placeholder_names.map((x) => String(x).trim().toLowerCase()));
      const n = cis.length;
      const uf = makeUnion(n);
      const groups = [];
      const keyed = (fn) => {
        const buckets = new Map();
        for (const ci of cis) {
          const key = fn(ci);
          if (key) { if (!buckets.has(key)) buckets.set(key, []); buckets.get(key).push(ci.idx); }
        }
        return buckets;
      };
      const ndKey = (ci) => {
        const name = get(ci, 'name').toLowerCase();
        if (!name || placeholderNames.has(name)) return '';
        return ci.cls.toLowerCase() + '|' + name + '|' + get(ci, 'dns_domain').toLowerCase();
      };
      if (rules.includes('serial_number')) {
        const serialKey = (ci) => {
          const v = get(ci, 'serial_number').toLowerCase();
          return isPlaceholder(v, knownSerials) ? '' : v;
        };
        for (const members of keyed(serialKey).values()) {
          if (members.length > 1) {
            const shown = get(cis[members[0]], 'serial_number');
            groups.push(['duplicate_serial', "serial number '" + shown + "'", members]);
          }
        }
      }
      if (rules.includes('mac_address')) {
        const macKey = (ci) => {
          const v = get(ci, 'mac_address');
          const hexed = v ? normalizeMac(v) : null;
          if (hexed === null || macProblem(v) !== null) return '';
          return hexed;
        };
        for (const [key, members] of keyed(macKey)) {
          if (members.length > 1) groups.push(['duplicate_mac', "MAC address '" + formatMac(key) + "'", members]);
        }
      }
      if (rules.includes('name_domain')) {
        for (const members of keyed(ndKey).values()) {
          if (members.length > 1) groups.push(['duplicate_name_domain', '', members]);
        }
      }
      let fuzzyPairs = new Map();
      if (rules.includes('fuzzy_name')) {
        const threshold = dcfg.fuzzy_threshold, minLen = dcfg.fuzzy_min_length, limit = dcfg.fuzzy_max_cis_per_class;
        const perClass = new Map();
        for (const ci of cis) {
          const full = get(ci, 'name').toLowerCase();
          if (!full || placeholderNames.has(full)) continue;
          const norm = full.split('.')[0].replace(/[^a-z0-9]/g, '');
          if (norm.length < minLen) continue;
          const lc = ci.cls.toLowerCase();
          if (!perClass.has(lc)) perClass.set(lc, []);
          perClass.get(lc).push([ci.idx, norm, full]);
        }
        const pairs = new Map();
        const addPair = (a, b) => { if (!pairs.has(a)) pairs.set(a, []); pairs.get(a).push(b); };
        for (const [cls, entries] of perClass) {
          if (entries.length > limit) {
            warnings.push("Fuzzy name matching skipped for class '" + cls + "' (" + entries.length + ' CIs, limit ' + limit + ')');
            continue;
          }
          for (let i = 0; i < entries.length; i++) {
            const [ia, na] = entries[i];
            for (let j = i + 1; j < entries.length; j++) {
              const [ib, nb] = entries[j];
              if (Math.abs(na.length - nb.length) > 2) continue;
              if (rules.includes('name_domain') && ndKey(cis[ia]) === ndKey(cis[ib])) continue;
              const da = na.replace(/[^0-9]/g, ''), db = nb.replace(/[^0-9]/g, '');
              if (da !== db) {
                if (na.replace(/[0-9]/g, '') === nb.replace(/[0-9]/g, '')) continue;
              }
              const dist = levenshtein(na, nb);
              const ratio = 1 - dist / Math.max(na.length, nb.length);
              if (ratio >= threshold) { addPair(ia, ib); addPair(ib, ia); }
            }
          }
        }
        const sortedKeys = Array.from(pairs.keys()).sort((a, b) => a - b);
        for (const k of sortedKeys) fuzzyPairs.set(k, pairs.get(k).slice().sort((a, b) => a - b));
      }
      const peersByRule = [];
      for (const [, , members] of groups) {
        for (const m of members.slice(1)) uf.union(members[0], m);
        const peers = new Map();
        for (const m of members) peers.set(m, members.filter((o) => o !== m));
        peersByRule.push(peers);
      }
      for (const [a, others] of fuzzyPairs) for (const b of others) uf.union(a, b);

      const byCi = new Map();
      const addBy = (idx, code, msg) => { if (!byCi.has(idx)) byCi.set(idx, []); byCi.get(idx).push([code, msg]); };
      groups.forEach(([code, label, members], gi) => {
        for (const m of members) {
          const names = peersByRule[gi].get(m).map((o) => cis[o].name);
          const msg = code === 'duplicate_name_domain' ? 'Same name and domain as ' + peersText(names)
            : 'Shares ' + label + ' with ' + peersText(names);
          addBy(m, code, msg);
        }
      });
      for (const [a, others] of fuzzyPairs) {
        addBy(a, 'similar_name', 'Name is very similar to ' + peersText(others.map((o) => cis[o].name)));
      }
      for (const ci of cis) {
        for (const [code, msg] of byCi.get(ci.idx) || []) addIssue(code, msg, ci);
        push('duplicates', ci, uf.find(ci.idx) !== ci.idx ? 0.0 : 1.0);
      }
      active.duplicates = cis.length > 0;
    }

    // staleness
    {
      const scfg = cfg.staleness;
      const daysMap = lowerMap(scfg.days);
      const skip = new Set(scfg.skip_install_status.map((s) => String(s).trim().toLowerCase()));
      const fields = scfg.fields;
      for (const ci of cis) {
        if (skip.has(get(ci, 'install_status').toLowerCase())) continue;
        const cl = ci.cls.toLowerCase();
        const limit = daysMap.has(cl) ? daysMap.get(cl) : daysMap.get('default');
        let used = null, stamp = null;
        for (const field of fields) {
          stamp = get(ci, field) ? parseTimestamp(get(ci, field)) : null;
          if (stamp !== null) { used = field; break; }
        }
        if (stamp === null) {
          addIssue('no_timestamp', 'No usable ' + fields.join(' or ') + ' value', ci);
          push('staleness', ci, 0.0);
          continue;
        }
        const age = Math.floor((asOfEnd - stamp) / 86400);
        if (age > limit) {
          addIssue('stale', 'Not seen for ' + age + ' days (limit ' + numText(limit) + '), from ' + used, ci);
          push('staleness', ci, 0.0);
        } else push('staleness', ci, 1.0);
      }
      active.staleness = items.staleness.length > 0;
    }

    // orphans
    if (inventory.has_relationships) {
      const exempt = new Set(cfg.orphans.exempt_classes.map((c) => String(c).trim().toLowerCase()));
      const relItems = [];
      const connected = new Set();
      for (const rel of inventory.rels) {
        const p = resolve(rel.parent), c = resolve(rel.child);
        const pText = p !== null ? cis[p].name : rel.parent || '(empty)';
        const cText = c !== null ? cis[c].name : rel.child || '(empty)';
        let label = pText + ' -> ' + cText;
        if (rel.type) label += ' (' + rel.type + ')';
        let cls = null;
        if (p !== null && c === null) cls = cis[p].cls;
        else if (c !== null && p === null) cls = cis[c].cls;
        else if (p !== null) cls = cis[p].cls;
        const subjectId = rel.parent + ' > ' + rel.child;
        if (p === null || c === null) {
          const missing = [];
          if (p === null) missing.push(rel.parent ? "parent '" + rel.parent + "'" : 'parent (empty)');
          if (c === null) missing.push(rel.child ? "child '" + rel.child + "'" : 'child (empty)');
          addIssue('dangling_relationship', 'Relationship ' + label + ' points to a missing CI: ' + missing.join(' and '), null,
            { subject_class: cls || '', subject_id: subjectId });
          relItems.push([cls, 0.0]);
        } else if (p === c) {
          addIssue('self_relationship', 'Relationship ' + label + ' links a CI to itself', null,
            { subject_class: cls || '', subject_id: subjectId });
          relItems.push([cls, 0.0]);
        } else {
          connected.add(p); connected.add(c);
          validRels.push([p, c]);
          relItems.push([cls, 1.0]);
        }
      }
      for (const ci of cis) {
        if (exempt.has(ci.cls.toLowerCase())) continue;
        if (connected.has(ci.idx)) push('orphans', ci, 1.0);
        else { addIssue('no_relationships', 'Has no relationships to other CIs', ci); push('orphans', ci, 0.0); }
      }
      for (const it of relItems) items.orphans.push(it);
      active.orphans = items.orphans.length > 0;
    } else {
      warnings.push('No relationships export given; the orphans dimension is skipped');
    }

    // correctness
    {
      const kcfg = cfg.correctness;
      const allowed = new Set(kcfg.allowed_install_status.map((a) => String(a).trim().toLowerCase()));
      const names = new Set(kcfg.placeholder_names.map((a) => String(a).trim().toLowerCase()));
      const knownSerials = new Set(kcfg.placeholder_serials);
      const ownFields = kcfg.ownership.fields;
      const minFilled = kcfg.ownership.min_filled;
      const tsFields = cfg.staleness.fields;
      for (const ci of cis) {
        let checks = 0, passed = 0;
        const result = (ok) => { checks++; if (ok) passed++; };
        const name = get(ci, 'name');
        if (name) {
          const bad = names.has(name.toLowerCase());
          if (bad) addIssue('placeholder_name', "Name '" + name + "' looks like a placeholder", ci);
          result(!bad);
        }
        const ip = get(ci, 'ip_address');
        if (ip) {
          const problem = ipProblem(ip);
          if (problem) addIssue('invalid_ip', "IP address '" + ip + "' is invalid: " + problem, ci);
          result(problem === null);
        }
        const mac = get(ci, 'mac_address');
        if (mac) {
          const problem = macProblem(mac);
          if (problem) addIssue('invalid_mac', "MAC address '" + mac + "' is invalid: " + problem, ci);
          result(problem === null);
        }
        const serial = get(ci, 'serial_number');
        if (serial) {
          const bad = isPlaceholder(serial, knownSerials);
          if (bad) addIssue('placeholder_serial', "Serial number '" + serial + "' is a placeholder", ci);
          result(!bad);
        }
        const status = get(ci, 'install_status');
        if (status) {
          const ok = allowed.has(status.toLowerCase());
          if (!ok) addIssue('unknown_install_status', "Unknown install_status '" + status + "'", ci);
          result(ok);
        }
        for (const field of tsFields) {
          const raw = get(ci, field);
          if (!raw) continue;
          const stamp = parseTimestamp(raw);
          if (stamp === null) { addIssue('invalid_timestamp', field + " '" + raw + "' is not a valid date", ci); result(false); }
          else if (stamp > asOfEnd) { addIssue('invalid_timestamp', field + " '" + raw + "' is in the future", ci); result(false); }
          else result(true);
        }
        const filled = ownFields.filter((f) => get(ci, f)).length;
        const owned = filled >= minFilled;
        if (!owned) {
          const fieldsText = ownFields.join(', ');
          addIssue('no_owner', minFilled === 1 ? 'No ownership: ' + fieldsText + ' are all empty'
            : 'Ownership incomplete: ' + filled + ' of ' + minFilled + ' needed from ' + fieldsText, ci);
        }
        result(owned);
        push('correctness', ci, passed / checks);
      }
      active.correctness = cis.length > 0;
    }

    // csdm
    if (cfg.csdm.enabled) {
      if (!inventory.has_relationships) {
        warnings.push('CSDM checks need a relationships export; they were skipped');
      } else {
        const roles = new Map();
        for (const role of Object.keys(cfg.csdm.classes)) {
          for (const cls of cfg.csdm.classes[role]) roles.set(String(cls).trim().toLowerCase(), role);
        }
        const neighbours = new Map();
        const link = (a, b) => { if (!neighbours.has(a)) neighbours.set(a, []); neighbours.get(a).push(b); };
        for (const [p, c] of validRels) { link(p, c); link(c, p); }
        const needs = {
          business_service: [['technical_service', 'application_service', 'business_application'],
            'Business service is not linked to any technical service, application service or business application'],
          technical_service: [['application_service', null],
            'Technical service is not linked to any application service or configuration item'],
          application_service: [[null], 'Application service is not linked to any configuration item'],
          business_application: [['application_service'], 'Business application is not linked to any application service'],
        };
        const roleOf = (ci) => (roles.has(ci.cls.toLowerCase()) ? roles.get(ci.cls.toLowerCase()) : null);
        for (const ci of cis) {
          const role = roleOf(ci);
          if (role === null || !Object.prototype.hasOwnProperty.call(needs, role)) continue;
          const [wanted, message] = needs[role];
          const linked = (neighbours.get(ci.idx) || []).some((o) => wanted.includes(roleOf(cis[o])));
          if (!linked) addIssue('csdm_unlinked', message, ci);
          push('csdm', ci, linked ? 1.0 : 0.0);
        }
        active.csdm = items.csdm.length > 0;
      }
    }

    return assemble();

    function assemble() {
      const weights = cfg.weights;
      const weight = (dim) => (Object.prototype.hasOwnProperty.call(weights, dim) ? Number(weights[dim]) : 0);
      const mean = (vals) => { let t = 0.0; for (const v of vals) t += v; return 100.0 * t / vals.length; };
      const order = new Map(Object.keys(CODES).map((c, i) => [c, i]));
      const dims = [];
      const dimScores = {};
      for (const dim of DIMENSIONS) {
        if (!active[dim]) continue;
        const vals = items[dim].map((x) => x[1]);
        const s = mean(vals);
        dimScores[dim] = s;
        dims.push({
          id: dim, label: DIMENSION_LABELS[dim],
          weight: Object.prototype.hasOwnProperty.call(weights, dim) ? weights[dim] : 0,
          score: r1(s), items: vals.length, failing: vals.filter((v) => v < 1).length,
        });
      }
      const used = Object.keys(dimScores).filter((d) => weight(d) > 0);
      let overall = 0.0;
      if (used.length) {
        let num = 0.0, den = 0.0;
        for (const d of used) { num += weight(d) * dimScores[d]; den += weight(d); }
        overall = num / den;
      }
      const classNames = new Map();
      for (const ci of cis) { const k = ci.cls.toLowerCase(); if (!classNames.has(k)) classNames.set(k, ci.cls); }
      const classes = [];
      for (const [key, label] of classNames) {
        const scores = {};
        for (const dim of DIMENSIONS) {
          const vals = items[dim].filter((x) => x[0] !== null && x[0].toLowerCase() === key).map((x) => x[1]);
          if (vals.length) scores[dim] = mean(vals);
        }
        let num = 0.0, den = 0.0;
        for (const d of Object.keys(scores).filter((x) => weight(x) > 0)) { num += weight(d) * scores[d]; den += weight(d); }
        const rounded = {};
        for (const d of Object.keys(scores)) rounded[d] = r1(scores[d]);
        classes.push({
          class: label, ci_count: cis.filter((ci) => ci.cls.toLowerCase() === key).length,
          overall: r1(den ? num / den : 0.0), scores: rounded,
        });
      }
      classes.sort((a, b) => {
        if (a.overall !== b.overall) return a.overall - b.overall;
        const la = a.class.toLowerCase(), lb = b.class.toLowerCase();
        return la < lb ? -1 : la > lb ? 1 : 0;
      });
      const ciScores = cis.map((ci) => {
        const vals = values[ci.idx];
        let num = 0.0, den = 0.0;
        for (const d of DIMENSIONS) {
          if (d in vals && active[d] && weight(d) > 0) { num += weight(d) * vals[d]; den += weight(d); }
        }
        return den ? 100.0 * num / den : null;
      });
      const dimRank = new Map(DIMENSIONS.map((d, i) => [d, i]));
      const byCi = new Map();
      const relIssues = [];
      for (const issue of issues) {
        if (issue.subject_type === 'ci') { if (!byCi.has(issue.idx)) byCi.set(issue.idx, []); byCi.get(issue.idx).push(issue); }
        else relIssues.push(issue);
      }
      const pub = (s) => ({ dimension: s.dimension, severity: s.severity, code: s.code, message: s.message });
      const ranked = Array.from(byCi.keys()).sort((a, b) => {
        const ka = ciScores[a] === null ? -1.0 : r1(ciScores[a]);
        const kb = ciScores[b] === null ? -1.0 : r1(ciScores[b]);
        return ka !== kb ? ka - kb : a - b;
      });
      const failing = [];
      for (const idx of ranked) {
        const ci = cis[idx];
        const list = byCi.get(idx).slice().sort((a, b) =>
          dimRank.get(a.dimension) - dimRank.get(b.dimension) ||
          SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] ||
          order.get(a.code) - order.get(b.code));
        failing.push({
          subject_type: 'ci', ci_id: ci.id, name: ci.name, class: ci.cls,
          score: ciScores[idx] === null ? null : r1(ciScores[idx]), issues: list.map(pub),
        });
      }
      for (const issue of relIssues) {
        failing.push({
          subject_type: 'relationship', ci_id: issue.subject_id, name: '', class: issue.subject_class,
          score: null, issues: [pub(issue)],
        });
      }
      const overallR = r1(overall);
      return {
        tool: 'cmdbscore', version: VERSION, as_of: asOf,
        summary: {
          overall: overallR, grade: grade(overallR), ci_count: cis.length,
          relationship_count: inventory.rels.length, class_count: classes.length,
          failing_cis: byCi.size, issue_count: issues.length,
        },
        dimensions: dims, classes: classes, failing: failing, warnings: warnings,
      };
    }
  }

  // ---------------------------------------------------------------- reports

  const fmt = (x) => x.toFixed(1);
  const md = (t) => String(t).replace(/\|/g, '\\|').replace(/\r/g, ' ').replace(/\n/g, ' ');

  function toMarkdown(result, top) {
    top = top === undefined ? 25 : top;
    const s = result.summary;
    const lines = [
      '## CMDB health report', '',
      '**Overall score: ' + fmt(s.overall) + ' / 100 (grade ' + s.grade + ')**, as of ' + result.as_of + '.',
      s.ci_count + ' CIs in ' + s.class_count + ' classes and ' + s.relationship_count +
        ' relationships; ' + s.failing_cis + ' CIs have issues (' + s.issue_count + ' issues in all).',
      '', '### Dimensions', '',
      '| Dimension | Weight | Score | Items | Failing |', '| --- | ---: | ---: | ---: | ---: |',
    ];
    for (const d of result.dimensions) {
      lines.push('| ' + d.label + ' | ' + String(d.weight) + ' | ' + fmt(d.score) + ' | ' + d.items + ' | ' + d.failing + ' |');
    }
    const present = result.dimensions.map((d) => d.id);
    lines.push('', '### Classes', '',
      '| Class | CIs | Overall | ' + present.map((d) => DIMENSION_LABELS[d]).join(' | ') + ' |',
      '| --- | ---: | ---: |' + ' ---: |'.repeat(present.length));
    for (const c of result.classes) {
      const cells = present.map((d) => (d in c.scores ? fmt(c.scores[d]) : '-'));
      lines.push('| ' + md(c.class) + ' | ' + c.ci_count + ' | ' + fmt(c.overall) + ' | ' + cells.join(' | ') + ' |');
    }
    const failing = result.failing;
    if (failing.length) {
      lines.push('', '### Lowest-scoring items (' + Math.min(top, failing.length) + ' of ' + failing.length + ')', '',
        '| Score | Name | Class | Issues |', '| ---: | --- | --- | --- |');
      for (const item of failing.slice(0, top)) {
        const sc = item.score === null ? '-' : fmt(item.score);
        let messages = item.issues.slice(0, 3).map((i) => i.message).join('; ');
        const extra = item.issues.length - 3;
        if (extra > 0) messages += '; and ' + extra + ' more';
        lines.push('| ' + sc + ' | ' + md(item.name || item.ci_id) + ' | ' + md(item.class) + ' | ' + md(messages) + ' |');
      }
    }
    if (result.warnings.length) {
      lines.push('', '### Warnings', '');
      for (const w of result.warnings) lines.push('- ' + md(w));
    }
    lines.push('');
    return lines.join('\n');
  }

  const CSV_COLUMNS = ['subject_type', 'ci_id', 'name', 'class', 'ci_score', 'dimension', 'severity', 'code', 'reason', 'remediation'];
  const safeCell = (t) => (['=', '+', '-', '@', '\t', '\r'].includes(t.charAt(0)) ? "'" + t : t);
  const csvField = (v) => (/[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v);

  function failingCsv(result) {
    const rows = [CSV_COLUMNS];
    for (const item of result.failing) {
      const sc = item.score === null ? '' : fmt(item.score);
      for (const issue of item.issues) {
        rows.push([item.subject_type, safeCell(item.ci_id), safeCell(item.name), safeCell(item.class), sc,
          issue.dimension, issue.severity, issue.code, safeCell(issue.message), CODES[issue.code].remediation]);
      }
    }
    return rows.map((r) => r.map(csvField).join(',')).join('\n') + '\n';
  }

  function toJson(result) { return JSON.stringify(result, null, 2) + '\n'; }

  function run(files, configText, asOf) {
    const cfg = loadConfig(configText);
    return score(buildInventory(files, cfg), cfg, asOf);
  }

  return {
    VERSION: VERSION, DIMENSIONS: DIMENSIONS, DIMENSION_LABELS: DIMENSION_LABELS, CODES: CODES,
    defaultConfig: defaultConfig, mergeConfig: mergeConfig, loadConfig: loadConfig,
    normKey: normKey, parseCsv: parseCsv, parseJsonRecords: parseJsonRecords,
    buildInventory: buildInventory, score: score, run: run,
    toMarkdown: toMarkdown, failingCsv: failingCsv, toJson: toJson,
    ipProblem: ipProblem, macProblem: macProblem, parseTimestamp: parseTimestamp,
    levenshtein: levenshtein, grade: grade,
  };
});
