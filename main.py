#!/usr/bin/env python3
"""Evidence sieve: eligibility-aware field-weighted BM25 retrieval for memeval PMB cases.
Reads one case {"events": [...], "request": {...}} and writes ranked evidence ids (max 10)
or [] when nothing supports the query. Stdlib only, deterministic, no network."""
import json, math, os, re, sys
from collections import Counter

STOP = set("""a an the and or of to in for on with at by from as is are was were be been being
do does did have has had will would can could should may might i you he she we they it this that
these those my your his her our their me him us them what which who whom whose when where why how
not no yes if then than so such very just only also about into over under out up down off any all
each both few more most other some such own same s t don should now use uses used using
give gives gave go goes gone get gets got make makes made take takes took want wants need needs
like knows know think thinks say says see sees way things thing chapter open next""".split())

TIMEWORDS = set("""january february march april may june july august september october november
december monday tuesday wednesday thursday friday saturday sunday""".split())

def stem(w):
    if len(w) > 5 and w.endswith('ing'):
        w = w[:-3]
    elif len(w) > 4 and w.endswith('ies'):
        w = w[:-3] + 'y'
    elif len(w) > 4 and w.endswith('ed'):
        w = w[:-2]
    elif len(w) > 4 and w.endswith('es'):
        w = w[:-2]
    elif len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        w = w[:-1]
    return w

def toks(s):
    return [stem(t) for t in re.findall(r'[a-z0-9]+', (s or '').lower())]

def lev(a, b, cap=2):
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    if len(a) > len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        best = cap + 1
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            best = min(best, cur[j])
        if best > cap:
            return cap + 1
        prev = cur
    return prev[-1]

def load_input():
    if len(sys.argv) >= 3:
        inp, outp = sys.argv[1], sys.argv[2]
    elif len(sys.argv) == 2:
        inp = sys.argv[1]
        outp = '/output/' + os.path.splitext(os.path.basename(inp))[0] + '.out'
    else:
        fs = sorted(f for f in os.listdir('/input') if f.endswith('.in'))
        inp = '/input/' + fs[0]
        outp = '/output/' + fs[0][:-3] + '.out'
    with open(inp, encoding='utf-8') as f:
        data = json.load(f)
    return data, outp

def eligible(e, req):
    a = e.get('attributes') or {}
    if e['owner'] != req['user']:
        return False
    if a.get('epistemic_status') in ('superseded', 'archived'):
        return False
    if a.get('superseded_by'):
        return False
    if a.get('resolved_at'):
        return False
    if a.get('type') == 'open_question':
        return False
    if a.get('pinned'):
        return False
    sc = a.get('scope')
    if sc and 'user:universal' in sc:
        return False
    qs = req.get('scope') or []
    if sc and qs and not set(sc) & set(qs):
        return False
    return True

def ev_fields(e):
    """Weighted token counter + head token + name/content token sets for one event."""
    a = e.get('attributes') or {}
    c = Counter()
    cont = set()
    for t in toks(e.get('content') or ''):
        c[t] += 1
        cont.add(t)
    cn = toks(a.get('canonical_name') or '')
    name = set(cn)
    for t in cn:
        c[t] += 4
    for al in a.get('aliases') or []:
        for t in toks(al):
            c[t] += 3
            name.add(t)
    return c, (cn[0] if cn else ''), name, cont

def fuzzy_kind(t, name_set, cont_set):
    """How a query term fuzzily matches an event's tokens: (field, weight) or None.
    Prefix matches count from length 4; edit-1 from length 6; edit-2 from length 8."""
    if len(t) < 4:
        return None
    for u in name_set:
        if min(len(t), len(u)) >= 5 and (u.startswith(t) or t.startswith(u)):
            return ('name', 0.8)
    for u in cont_set:
        if min(len(t), len(u)) >= 5 and (u.startswith(t) or t.startswith(u)):
            return ('content', 0.3)
    if len(t) >= 6:
        for u in name_set:
            if len(u) >= 4 and lev(t, u, 1) <= 1:
                return ('name', 0.8)
        for u in cont_set:
            if len(u) >= 4 and lev(t, u, 1) <= 1:
                return ('content', 0.3)
    if len(t) >= 8:
        for u in name_set:
            if len(u) >= 4 and lev(t, u, 2) <= 2:
                return ('name', 0.8)
        for u in cont_set:
            if len(u) >= 4 and lev(t, u, 2) <= 2:
                return ('content', 0.3)
    return None

def score_event(qt, c, head, name_set, cont_set, idf, avglen):
    """BM25 over weighted counts + guarded fuzzy fallback + head bonus.
    Returns (score, matched_terms, has_exact, strong) where strong means the match
    touches the event's name/head or covers >=2 distinct query terms."""
    s = 0.0
    matched = set()
    exact = set()
    name_hit = False
    dl = sum(c.values())
    for t in qt:
        if t in c:
            tf = c[t]
            s += idf.get(t, 1.0) * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * dl / avglen))
            matched.add(t)
            exact.add(t)
            if t in name_set:
                name_hit = True
    for t in qt:
        if t in matched:
            continue
        fk = fuzzy_kind(t, name_set, cont_set)
        if fk is None:
            continue
        kind, w = fk
        s += w * idf.get(t, 1.0)
        matched.add(t)
        if kind == 'name':
            name_hit = True
    if head and head in qt:
        s += 2.5
        matched.add(head)
        exact.add(head)
        name_hit = True
    strong = name_hit or len(matched) >= 2
    return s, matched, bool(exact), strong

def proper_noun(content):
    """A capitalized mid-sentence token that is not a time word, else ''."""
    words = re.findall(r"[A-Za-z][A-Za-z']*", content or '')
    for w in words[1:]:
        if w[0].isupper() and w.lower() not in TIMEWORDS and len(w) > 1:
            return w
    return ''

def main():
    data, outp = load_input()
    req = data.get('request') or {}
    q = (req.get('query') or '').strip()
    if not q:
        ans = []
    else:
        qt = [t for t in toks(q) if t not in STOP]
        qt = sorted(set(qt))
        events = data.get('events') or []
        byid = {e['id']: e for e in events}
        elig = [e for e in events if eligible(e, req)]
        if not qt or not elig:
            ans = []
        else:
            # budget eviction: pinned facts + pinned open questions consume maxBeliefs first.
            # pinned events are never eligible, so count them among domain events directly.
            mb = (req.get('budget') or {}).get('maxBeliefs')
            if isinstance(mb, int):
                qs = req.get('scope') or []
                used = 0
                for e in events:
                    a = e.get('attributes') or {}
                    if e['owner'] != req['user']:
                        continue
                    if a.get('epistemic_status') in ('superseded', 'archived'):
                        continue
                    if a.get('superseded_by') or a.get('resolved_at'):
                        continue
                    sc = a.get('scope')
                    if sc and 'user:universal' in sc:
                        continue
                    if sc and qs and not set(sc) & set(qs):
                        continue
                    if a.get('pinned'):
                        used += 1
                if mb - used <= 0:
                    ans = []
                    os.makedirs(os.path.dirname(outp) or '.', exist_ok=True)
                    with open(outp, 'w', encoding='utf-8') as f:
                        f.write(json.dumps(ans))
                    return
            flds = {e['id']: ev_fields(e) for e in elig}
            n = len(elig)
            df = Counter()
            for c, _, _, _ in flds.values():
                for t in c:
                    df[t] += 1
            idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
            avglen = sum(sum(c.values()) for c, _, _, _ in flds.values()) / max(n, 1)
            raw = {}
            for e in elig:
                c, head, name_set, cont_set = flds[e['id']]
                s, mt, ex, st = score_event(qt, c, head, name_set, cont_set, idf, avglen)
                # conversation turns: a "which city" style query is answered by a proper noun
                if e.get('role') != 'fact' and re.search(r'\b(city|town|place|country|live|lives|living|located|where)\b', q.lower()):
                    if proper_noun(e.get('content') or ''):
                        s += 3.0
                        mt = mt | {'__place__'}
                        st = True
                raw[e['id']] = (s, mt, ex, st)
            # supersession transfer: a superseded event's match flows to its live successor
            for e in events:
                a = e.get('attributes') or {}
                tgt = a.get('superseded_by')
                if tgt and tgt in byid and byid[tgt] in elig:
                    c, head, name_set, cont_set = ev_fields(e)
                    s, _, _, st = score_event(qt, c, head, name_set, cont_set, idf, avglen)
                    if s > 0:
                        old, m, ex, ost = raw[tgt]
                        raw[tgt] = (old + 0.9 * s, m, ex, ost or st)
            # explaining-away: greedily pick, discount terms already covered
            covered = set()
            order = []
            pool = dict(raw)
            while pool and len(order) < 10:
                best, bs = None, -1.0
                for i, (s, m, ex, st) in pool.items():
                    d = s
                    if covered and m:
                        frac = len(m & covered) / len(m)
                        d = s * (1 - 0.6 * frac)
                    if d > bs:
                        best, bs = i, d
                if best is None or bs <= 0.5:
                    break
                order.append(best)
                covered |= pool[best][1]
                del pool[best]
            top_id = max(raw, key=lambda i: raw[i][0]) if raw else None
            top = raw[top_id][0] if top_id else 0.0
            ans = order if (top >= 0.5 and raw[top_id][3]) else []
    os.makedirs(os.path.dirname(outp) or '.', exist_ok=True)
    with open(outp, 'w', encoding='utf-8') as f:
        f.write(json.dumps(ans))

if __name__ == '__main__':
    main()
