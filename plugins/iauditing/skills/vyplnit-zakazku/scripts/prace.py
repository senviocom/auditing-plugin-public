"""The working folder of /vyplnit-zakazku: one state file, the same output every run.

  python3 prace.py add <folder> <changes.json> [<changes.json> ...]
  python3 prace.py body <folder> <numbers>         e.g. "3,7,41-58"
  python3 prace.py render <folder>

The state lives in <folder>/stav.json. `add` merges small change files into
it (one per procedure keeps every command short), gives new sporné body their
permanent numbers and rewrites podklady.md, postup.md, sporne-body.md,
zapsano.md and sporne-body.html from it. Nothing is written when a change file
has a problem: the problems are printed and the exit code is 1. `body` prints
the points with those numbers as JSON (to apply an answer like "41-58: Ano").

A change file (JSON), every key optional:
  {"engagement": "PROBIS Audit a.s.", "client": "PROBIS Audit a.s.", "year": 2026,
   "registers": false, "batch": 1,
   "sources": [{"name": "smlouva-o-najmu.docx", "what": "nájemní smlouva", "asOf": "1. 12. 2023"}],
   "procedures": [{"no": "101", "name": "Stálá složka", "batch": 1, "state": "hotovo",
                   "uploaded": ["smlouva-o-najmu.docx"], "attached": 3, "uploadYourself": [], "note": ""}],
   "points": [{"procedure": "101", "order": 7,
               "question": {"no": "7", "section": null, "text": "…", "type": "yes_no",
                            "questionId": "…", "sectionId": null},
               "kind": "chybí", "group": {"name": "…", "kind": "doklad", "resolves": "výpis z ESM"},
               "proposal": "", "evidence": "", "reason": "…"}],
   "written": [{"procedure": "101", "question": {"no": "7", "section": null, "text": "…"},
                "answer": "Ano", "source": "výpis z OR, s. 1", "files": ["vypis.pdf"], "point": 12}],
   "resolved": [{"point": 13, "how": "zodpovězeno v iAuditingu"}]}

`kind` is "k posouzení" or "chybí"; a "chybí" point has a group whose kind is
"rejstřík", "doklad", "klient" or "auditor". `order` is the question's place
in the procedure as the app shows it. A written answer with `point` resolves
that point. Numbers: per procedure, its new "k posouzení" points first (in
the app's order), then its "chybí" points group by group (rejstřík, doklad,
klient, auditor), continuing from the highest number; never renumbered.

Standard library only. Text is client data: it stays in the folder.
"""
import html
import json
import os
import re
import sys
import unicodedata

STATE = 'stav.json'
KINDS = ['k posouzení', 'chybí']
GROUP_KINDS = ['rejstřík', 'doklad', 'klient', 'auditor']
TYPE_LABELS = {'text': 'Text', 'yes_no': 'Ano/Ne', 'single_select': 'Výběr jedné možnosti',
               'multi_select': 'Výběr více možností', 'date': 'Datum'}
OPEN, DONE = 'otevřený', 'vyřešeno'
DETAILS = (('Návrh', 'proposal'), ('Doklad', 'evidence'), ('Důvod', 'reason'))


class Problem(Exception):
    pass


def fold(s):
    """Lower case without diacritics, for matching "chybi" to "chybí"."""
    s = unicodedata.normalize('NFKD', str(s or '').strip().lower())
    return ''.join(c for c in s if not unicodedata.combining(c))


def canon(value, allowed, what):
    for a in allowed:
        if fold(value) == fold(a):
            return a
    raise Problem(f'{what} must be one of {", ".join(allowed)} (got {value!r})')


def empty_state():
    return {'engagement': '', 'client': '', 'year': '', 'registers': False, 'batch': None,
            'sources': [], 'procedures': [], 'points': [], 'written': []}


def load(folder):
    p = os.path.join(folder, STATE)
    if not os.path.exists(p):
        return empty_state()
    with open(p, encoding='utf-8') as f:
        state = json.load(f)
    for k, v in empty_state().items():
        state.setdefault(k, v)
    return state


def proc_key(no):
    """App order fallback: 101 < 102 < 180 < 1010; text after numbers."""
    m = re.match(r'^(\d+)', str(no))
    return (int(m.group(1)) if m else 10 ** 9, str(no))


def find_proc(state, no):
    for p in state['procedures']:
        if str(p['no']) == str(no):
            return p
    return None


def question(q, where, full=True):
    if not isinstance(q, dict):
        raise Problem(f'{where}: "question" is missing')
    out = {'no': str(q.get('no') or '').strip(), 'section': q.get('section') or None,
           'text': str(q.get('text') or '').strip()}
    if not out['no']:
        raise Problem(f'{where}: the question has no number')
    if not out['text']:
        raise Problem(f'{where}: question {out["no"]} has no full text (every question is listed with its text)')
    if full:
        if not q.get('questionId'):
            raise Problem(f'{where}: question {out["no"]} has no questionId')
        out.update({'type': q.get('type') or 'text', 'questionId': q['questionId'],
                    'sectionId': q.get('sectionId')})
    return out


def merge(state, change, label):
    """Applies one change file to state (in place). Returns the new points."""
    for k in ('engagement', 'client', 'year', 'registers', 'batch'):
        if k in change:
            state[k] = change[k]
    for s in change.get('sources') or []:
        if not s.get('name'):
            raise Problem(f'{label}: a source has no "name"')
        old = [x for x in state['sources'] if x['name'] == s['name']]
        if old:
            old[0].update(s)
        else:
            state['sources'].append(dict(s))
    for p in change.get('procedures') or []:
        if not p.get('no'):
            raise Problem(f'{label}: a procedure has no "no"')
        p = dict(p, no=str(p['no']))
        old = find_proc(state, p['no'])
        if old:
            for k in ('uploaded', 'uploadYourself'):
                if k in p:
                    p[k] = list(dict.fromkeys((old.get(k) or []) + (p[k] or [])))
            if 'attached' in p:
                p['attached'] = (old.get('attached') or 0) + int(p['attached'] or 0)
            old.update(p)
        else:
            state['procedures'].append(p)

    by_number = {pt['n']: pt for pt in state['points']}
    taken = {(pt['procedure'], pt['question']['questionId'], pt['question'].get('sectionId')) for pt in state['points']}
    fresh = []
    for i, raw in enumerate(change.get('points') or []):
        where = f'{label}, point {i + 1}'
        no = str(raw.get('procedure') or '')
        proc = find_proc(state, no)
        if not proc:
            raise Problem(f'{where}: procedure {no!r} is not in "procedures" (add it first, with its batch)')
        q = question(raw.get('question'), where)
        key = (no, q['questionId'], q['sectionId'])
        if key in taken:
            raise Problem(f'{where}: procedure {no}, question {q["no"]} is a sporný bod already (nothing written)')
        taken.add(key)
        kind = canon(raw.get('kind'), KINDS, f'{where}: "kind"')
        order = raw.get('order')
        if not isinstance(order, int) or isinstance(order, bool):
            raise Problem(f'{where}: "order" (the question\'s place in the procedure) must be a whole number')
        pt = {'procedure': no, 'batch': proc.get('batch'), 'order': order, 'question': q,
              'kind': kind, 'proposal': raw.get('proposal') or '', 'evidence': raw.get('evidence') or '',
              'reason': raw.get('reason') or '', 'state': OPEN}
        if kind == 'chybí':
            g = raw.get('group') or {}
            if not g.get('name'):
                raise Problem(f'{where}: a "chybí" point needs "group": {{"name", "kind"}}')
            gk = canon(g.get('kind'), GROUP_KINDS, f'{where}: "group.kind"')
            same = [x for x in state['points'] + fresh if x['procedure'] == no and x.get('group')
                    and x['group']['name'] == g['name']]
            numbered = [x for x in same if 'n' in x]
            if numbered:
                raise Problem(f'{where}: group {g["name"]!r} of procedure {no} is numbered already '
                              f'({ranges([x["n"] for x in numbered])}); groups never grow, give the point its own group')
            if same and same[0]['group']['kind'] != gk:
                raise Problem(f'{where}: group {g["name"]!r} is "{same[0]["group"]["kind"]}", not "{gk}" (groups never change)')
            pt['group'] = {'name': g['name'], 'kind': gk,
                           'resolves': g.get('resolves') or (same[0]['group'].get('resolves') if same else '') or ''}
        fresh.append(pt)

    # Numbers, per procedure: k posouzení first, then group by group.
    n = max(by_number, default=0)
    for no in sorted({pt['procedure'] for pt in fresh}, key=lambda x: [p['no'] for p in state['procedures']].index(x)):
        mine = [pt for pt in fresh if pt['procedure'] == no]
        judge = sorted((pt for pt in mine if pt['kind'] == 'k posouzení'), key=lambda pt: pt['order'])
        missing = [pt for pt in mine if pt['kind'] == 'chybí']
        first = {}
        for pt in missing:
            first[pt['group']['name']] = min(first.get(pt['group']['name'], 10 ** 9), pt['order'])
        missing.sort(key=lambda pt: (GROUP_KINDS.index(pt['group']['kind']), first[pt['group']['name']],
                                     pt['group']['name'], pt['order']))
        for pt in judge + missing:
            n += 1
            pt['n'] = n
            by_number[n] = pt
    state['points'] = sorted(state['points'] + fresh, key=lambda pt: pt['n'])

    def resolve(num, how, where):
        pt = by_number.get(int(num)) if str(num).isdigit() else None
        if not pt:
            raise Problem(f'{where}: there is no sporný bod {num}')
        if pt['state'] == DONE:
            raise Problem(f'{where}: sporný bod {num} is resolved already')
        pt['state'] = DONE
        if how:
            pt['how'] = how

    for i, w in enumerate(change.get('written') or []):
        where = f'{label}, written {i + 1}'
        no = str(w.get('procedure') or '')
        if not find_proc(state, no):
            raise Problem(f'{where}: procedure {no!r} is not in "procedures"')
        q = question(w.get('question'), where, full=False)
        if 'answer' not in w or w['answer'] in (None, ''):
            raise Problem(f'{where}: no "answer"')
        entry = {'procedure': no, 'question': q, 'answer': w['answer'], 'source': w.get('source') or '',
                 'files': list(w.get('files') or [])}
        if w.get('point') is not None:
            if not str(w['point']).isdigit():
                raise Problem(f'{where}: "point" must be a sporný bod number')
            entry['point'] = int(w['point'])
            resolve(w['point'], 'zapsáno: ' + answer_text(w['answer']), where)
        if entry not in state['written']:
            state['written'].append(entry)
    for i, r in enumerate(change.get('resolved') or []):
        resolve(r.get('point') if isinstance(r, dict) else r, r.get('how') if isinstance(r, dict) else '',
                f'{label}, resolved {i + 1}')
    return fresh


# ---------------------------------------------------------------- text helpers

def answer_text(a):
    if isinstance(a, list):
        return ', '.join(str(x) for x in a)
    return str(a)


def qref(q):
    s = f'otázka {q["no"]}'
    if q.get('section'):
        s += f' (sekce {q["section"]})'
    return s


def ranges(nums):
    """[41, 42, 43, 50] -> "41–43, 50"."""
    nums = sorted(nums)
    out, start, prev = [], None, None
    for x in nums:
        if start is None:
            start = prev = x
        elif x == prev + 1:
            prev = x
        else:
            out.append(f'{start}–{prev}' if prev != start else str(start))
            start = prev = x
    if start is not None:
        out.append(f'{start}–{prev}' if prev != start else str(start))
    return ', '.join(out)


def group_label(g):
    k, r = g['kind'], g.get('resolves') or ''
    if k == 'rejstřík':
        return 'doplní veřejný rejstřík' + (f' ({r})' if r else '')
    if k == 'doklad':
        return 'doloží dokument' + (f': {r}' if r else '')
    if k == 'klient':
        return 'ví klient' + (f' ({r})' if r else '')
    return 'odpoví auditor' + (f' ({r})' if r else '')


def title(state, what):
    return f'{what} – {state["client"] or state["engagement"]} {state["year"]}'.rstrip()


def count(pts, kind):
    return sum(1 for pt in pts if pt['kind'] == kind)


def plural(n, one, few, many):
    return f'{n} {one if n == 1 else few if 2 <= n <= 4 else many}'


def proc_name(state, no):
    p = find_proc(state, no)
    return f'Procedura {no}' + (f' – {p["name"]}' if p and p.get('name') else '')


def batches(state):
    return sorted({p.get('batch') for p in state['procedures'] if p.get('batch') is not None})


def current_batch(state):
    if state.get('batch') is not None:
        return state['batch']
    b = batches(state)
    return b[-1] if b else None


def batch_title(state, b):
    procs = [p['no'] for p in state['procedures'] if p.get('batch') == b]
    if len(procs) > 2:
        span = f'{procs[0]}–{procs[-1]}'
    else:
        span = ', '.join(procs)
    return f'Dávka {b}' + (f' (procedury {span})' if procs else '')


def by_procedure(state, pts):
    order = [p['no'] for p in state['procedures']]
    out = {}
    for pt in sorted(pts, key=lambda pt: (order.index(pt['procedure']), pt['n'])):
        out.setdefault(pt['procedure'], []).append(pt)
    return out


def groups_of(pts):
    """The chybí points of one procedure as [(group, [points])], in number order."""
    out = {}
    for pt in sorted(pts, key=lambda pt: pt['n']):
        out.setdefault(pt['group']['name'], (pt['group'], []))[1].append(pt)
    return list(out.values())


def cell(s):
    return str(s if s is not None else '').replace('|', '\\|').replace('\n', ' ')


# ---------------------------------------------------------------- markdown

def podklady_md(state):
    lines = ['# ' + title(state, 'Podklady'), '',
             'Veřejné rejstříky: ' + ('ano, na žádost uživatele' if state.get('registers') else 'nepoužity'), '']
    if not state['sources']:
        lines.append('Zatím žádné.')
    for s in state['sources']:
        line = f'- **{s["name"]}**'
        if s.get('what'):
            line += f': {s["what"]}'
        if s.get('asOf'):
            line += f' (stav k {s["asOf"]})'
        lines.append(line)
    return '\n'.join(lines) + '\n'


def postup_md(state):
    lines = ['# ' + title(state, 'Postup'), '',
             '| Procedura | Název | Dávka | Stav | Zapsáno | K posouzení | Chybí | Soubory |',
             '|---|---|---|---|---|---|---|---|']
    for p in state['procedures']:
        pts = [pt for pt in state['points'] if pt['procedure'] == p['no'] and pt['state'] == OPEN]
        written = sum(1 for w in state['written'] if w['procedure'] == p['no'])
        files = f'nahráno {len(p.get("uploaded") or [])}, připojeno {p.get("attached") or 0}'
        if p.get('uploadYourself'):
            files += '; nahrát ručně: ' + ', '.join(p['uploadYourself'])
        lines.append('| ' + ' | '.join(cell(x) for x in (
            p['no'], p.get('name', ''), p.get('batch') or '', p.get('state') or 'čeká', written,
            count(pts, 'k posouzení'), count(pts, 'chybí'), files)) + ' |')
        if p.get('note'):
            lines.append(f'|  | {cell(p["note"])} |  |  |  |  |  |  |')
    return '\n'.join(lines) + '\n'


def sporne_md(state):
    lines = ['# ' + title(state, 'Sporné body'), '']
    if not state['points']:
        lines.append('Zatím žádné.')
    for pt in sorted(state['points'], key=lambda pt: pt['n']):
        q = pt['question']
        lines += [f'## {pt["n"]}. {proc_name(state, pt["procedure"])}, {qref(q)} – „{q["text"]}“', '',
                  f'- Dávka: {pt.get("batch") or ""}',
                  f'- Druh: {pt["kind"]}' + (f'; skupina „{pt["group"]["name"]}“ ({pt["group"]["kind"]}: '
                                             f'{group_label(pt["group"])})' if pt.get('group') else ''),
                  f'- Typ otázky: {TYPE_LABELS.get(q.get("type"), q.get("type") or "")}; questionId {q["questionId"]}; '
                  f'sectionId {q.get("sectionId") if q.get("sectionId") is not None else "–"}',
                  f'- Stav: {pt["state"]}' + (f' ({pt["how"]})' if pt.get('how') else '')]
        for label, k in DETAILS:
            if pt.get(k):
                lines.append(f'- {label}: {pt[k]}')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def zapsano_md(state):
    lines = ['# ' + title(state, 'Zapsáno'), '']
    if not state['written']:
        lines.append('Zatím nic.')
    order = [p['no'] for p in state['procedures']]
    current = None
    for w in sorted(state['written'], key=lambda w: order.index(w['procedure'])):
        if w['procedure'] != current:
            current = w['procedure']
            lines += ['', f'## {proc_name(state, current)}', '']
        line = f'- {qref(w["question"])} – „{w["question"]["text"]}“: **{answer_text(w["answer"])}**'
        if w.get('source'):
            line += f' (zdroj: {w["source"]})'
        if w.get('files'):
            line += '; soubory: ' + ', '.join(w['files'])
        if w.get('point'):
            line += f'; sporný bod {w["point"]}'
        lines.append(line)
    return '\n'.join(lines).strip() + '\n'


# ---------------------------------------------------------------- html

CSS = """
body{font:15px/1.45 -apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#1d1d1f;background:#fff;max-width:960px;margin:0 auto;padding:16px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}
h3{font-size:16px;margin:18px 0 6px}h4{font-size:14px;margin:12px 0 4px;color:#444}
.meta{color:#555;margin:0 0 12px}.none{color:#666;font-style:italic;margin:4px 0}
ul{list-style:none;padding:0;margin:0}li{margin:3px 0}.n{display:inline-block;min-width:3.2em;font-weight:600}
details>summary{cursor:pointer}details .body{margin:4px 0 8px 3.2em;color:#333}details .body p{margin:2px 0}
.kind{color:#555}.q{color:#555}
@media print{details::details-content{content-visibility:visible;display:block}details>summary{list-style:none}}
@media (prefers-color-scheme:dark){body{background:#1c1c1e;color:#eee}.meta,.none,.kind,.q,h4{color:#aaa}details .body{color:#ccc}h2{border-color:#444}}
"""


def esc(s):
    return html.escape(str(s if s is not None else ''))


def point_line(pt):
    q = pt['question']
    return f'<span class="n">{pt["n"]}</span> <span class="q">{esc(qref(q))}</span> – {esc(q["text"])}'


def judge_html(state, pts):
    out = ['<h3>K posouzení</h3>']
    if not pts:
        return out + ['<p class="none">žádné</p>']
    for no, mine in by_procedure(state, pts).items():
        out.append(f'<h4>{esc(proc_name(state, no))}</h4><ul>')
        for pt in mine:
            body = ''.join(f'<p><b>{label}:</b> {esc(pt[k])}</p>' for label, k in DETAILS if pt.get(k))
            if pt['state'] == DONE:
                body += f'<p><b>Vyřešeno</b>{": " + esc(pt["how"]) if pt.get("how") else ""}</p>'
            out.append(f'<li><details><summary>{point_line(pt)}</summary><div class="body">{body or "–"}</div></details></li>')
        out.append('</ul>')
    return out


def missing_html(state, pts):
    out = ['<h3>Chybí</h3>']
    if not pts:
        return out + ['<p class="none">žádné</p>']
    for no, mine in by_procedure(state, pts).items():
        out.append(f'<h4>{esc(proc_name(state, no))}</h4><ul>')
        for g, gp in groups_of(mine):
            items = ''.join(f'<p>{point_line(pt)}</p>' for pt in gp)
            out.append(f'<li><details><summary><span class="n">{esc(ranges([pt["n"] for pt in gp]))}</span> '
                       f'· {esc(g["name"])} · <span class="kind">{esc(group_label(g))}</span> '
                       f'({plural(len(gp), "otázka", "otázky", "otázek")})</summary>'
                       f'<div class="body">{items}</div></details></li>')
        out.append('</ul>')
    return out


def sporne_html(state):
    heading = title(state, 'Sporné body')
    cur = current_batch(state)
    open_pts = [pt for pt in state['points'] if pt['state'] == OPEN]
    now = [pt for pt in open_pts if pt.get('batch') == cur]
    earlier = [pt for pt in open_pts if pt.get('batch') != cur]
    done = [pt for pt in state['points'] if pt['state'] == DONE]
    out = ['<!doctype html><html lang="cs"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           f'<title>{esc(heading)}</title><style>{CSS}</style></head><body>',
           f'<h1>{esc(heading)}</h1>',
           f'<p class="meta">Otevřené: {count(open_pts, "k posouzení")} k posouzení, '
           f'{count(open_pts, "chybí")} chybí. Odpovídejte čísly, např. „3: ano“ nebo „41–58: Ano“.</p>']
    out.append(f'<h2>{esc(batch_title(state, cur)) if cur is not None else "Aktuální dávka"}</h2>')
    out += judge_html(state, [p for p in now if p['kind'] == 'k posouzení'])
    out += missing_html(state, [p for p in now if p['kind'] == 'chybí'])
    out.append('<h2>Otevřené body z dřívějších dávek</h2>')
    if earlier:
        out.append(f'<details><summary>{plural(len(earlier), "bod", "body", "bodů")}</summary>')
        out += judge_html(state, [p for p in earlier if p['kind'] == 'k posouzení'])
        out += missing_html(state, [p for p in earlier if p['kind'] == 'chybí'])
        out.append('</details>')
    else:
        out.append('<p class="none">žádné</p>')
    out.append('<h2>Vyřešeno</h2>')
    if done:
        out.append(f'<details><summary>{plural(len(done), "bod", "body", "bodů")}</summary><ul>')
        for pt in sorted(done, key=lambda pt: pt['n']):
            how = f' <span class="kind">({esc(pt["how"])})</span>' if pt.get('how') else ''
            out.append(f'<li>{point_line(pt)}{how}</li>')
        out.append('</ul></details>')
    else:
        out.append('<p class="none">žádné</p>')
    out.append('</body></html>')
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------- commands

FILES = {'podklady.md': podklady_md, 'postup.md': postup_md, 'sporne-body.md': sporne_md,
         'zapsano.md': zapsano_md, 'sporne-body.html': sporne_html}


def write_all(folder, state):
    os.makedirs(folder, exist_ok=True)
    outputs = {STATE: json.dumps(state, ensure_ascii=False, indent=1) + '\n'}
    outputs.update({name: fn(state) for name, fn in FILES.items()})
    for name, text in outputs.items():
        tmp = os.path.join(folder, name + '.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, os.path.join(folder, name))


def summary(state, fresh):
    cur = current_batch(state)
    open_pts = [pt for pt in state['points'] if pt['state'] == OPEN]
    per = {}
    for no, pts in by_procedure(state, [pt for pt in open_pts if pt.get('batch') == cur]).items():
        missing = [pt for pt in pts if pt['kind'] == 'chybí']
        per[no] = {'k posouzení': count(pts, 'k posouzení'), 'chybí': len(missing), 'skupin': len(groups_of(missing))}
    return {'new': [{'n': pt['n'], 'procedure': pt['procedure'], 'question': pt['question']['no'],
                     'kind': pt['kind']} for pt in sorted(fresh, key=lambda pt: pt['n'])],
            'batch': cur, 'openInBatch': per,
            'open': {'k posouzení': count(open_pts, 'k posouzení'), 'chybí': count(open_pts, 'chybí')},
            'written': len(state['written']), 'files': sorted(FILES)}


def parse_numbers(spec):
    nums = []
    for part in re.split(r'[,\s]+', re.sub(r'\s*[-–]\s*', '-', spec.strip())):
        if not part:
            continue
        m = re.fullmatch(r'(\d+)\s*[-–]\s*(\d+)', part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if b < a or b - a > 2000:
                raise Problem(f'bad range {part!r}')
            nums += range(a, b + 1)
        elif part.isdigit():
            nums.append(int(part))
        else:
            raise Problem(f'bad number {part!r}')
    return nums


def main(argv):
    if len(argv) < 2 or argv[0] not in ('add', 'body', 'render'):
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    cmd, folder = argv[0], argv[1]
    try:
        state = load(folder)
        if cmd == 'add':
            if len(argv) < 3:
                raise Problem('add needs at least one change file')
            fresh = []
            for path in argv[2:]:
                with open(path, encoding='utf-8') as f:
                    try:
                        change = json.load(f)
                    except json.JSONDecodeError as e:
                        raise Problem(f'{path}: not valid JSON ({e})')
                fresh += merge(state, change, os.path.basename(path))
            write_all(folder, state)
            print(json.dumps(summary(state, fresh), ensure_ascii=False))
        elif cmd == 'render':
            write_all(folder, state)
            print(json.dumps(summary(state, []), ensure_ascii=False))
        else:
            if len(argv) < 3:
                raise Problem('body needs the numbers, e.g. "41-58"')
            by_number = {pt['n']: pt for pt in state['points']}
            want = parse_numbers(argv[2])
            print(json.dumps({'points': [by_number[n] for n in want if n in by_number],
                              'missing': [n for n in want if n not in by_number]}, ensure_ascii=False))
    except Problem as e:
        print(f'NOTHING WRITTEN: {e}', file=sys.stderr)
        return 1
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        print(f'NOTHING WRITTEN: a change file does not have the layout at the top of prace.py ({type(e).__name__}: {e})',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
