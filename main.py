#!/usr/bin/env python3
"""Evidence sieve: eligibility-aware field-weighted BM25 retrieval for memeval."""
import json, math, os, re, sys
from collections import Counter

ST = set("""a an the and or of to in for on with at by from as is are was were be been being
do does did have has had will would can could should may might i you he she we they it this that
these those my your his her our their me him us them what which who whom whose when where why how
not no yes if then than so such very just only also about into over under out up down off any all
each both few more most other some such own same s t don should now use uses used using
give gives gave go goes gone get gets got make makes made take takes took want wants need needs
like knows know think thinks say says see sees way things thing chapter open next""".split())

TW = set("""january february march april may june july august september october november
december monday tuesday wednesday thursday friday saturday sunday""".split())

def stem(w):
    for suf, rep, ml in (('ing', '', 5), ('ies', 'y', 4), ('ed', '', 4), ('es', '', 4)):
        if len(w) > ml and w.endswith(suf):
            return w[:-len(suf)] + rep
    if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        return w[:-1]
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

def load():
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
        return json.load(f), outp

def wr(outp, ans):
    os.makedirs(os.path.dirname(outp) or '.', exist_ok=True)
    with open(outp, 'w', encoding='utf-8') as f:
        f.write(json.dumps(ans))

def attrs(e):
    return e.get('attributes') or {}

def elig(e, req):
    a = attrs(e)
    if e['owner'] != req['user']:
        return False
    if a.get('epistemic_status') in ('superseded', 'archived'):
        return False
    if a.get('superseded_by') or a.get('resolved_at') or a.get('type') == 'open_question' or a.get('pinned'):
        return False
    sc = a.get('scope')
    if sc and 'user:universal' in sc:
        return False
    qs = req.get('scope') or []
    if sc and qs and not set(sc) & set(qs):
        return False
    return True

def fields(e):
    a = attrs(e)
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

def fuzz(t, name, cont):
    """Prefix (short side >=5), edit-1 (len>=6), edit-2 (len>=8); name hits weigh more."""
    if len(t) < 4:
        return None
    for u in name:
        if min(len(t), len(u)) >= 5 and (u.startswith(t) or t.startswith(u)):
            return ('name', 0.8)
    for u in cont:
        if min(len(t), len(u)) >= 5 and (u.startswith(t) or t.startswith(u)):
            return ('content', 0.3)
    if len(t) >= 6:
        for u in name:
            if len(u) >= 4 and lev(t, u, 1) <= 1:
                return ('name', 0.8)
        for u in cont:
            if len(u) >= 4 and lev(t, u, 1) <= 1:
                return ('content', 0.3)
    if len(t) >= 8:
        for u in name:
            if len(u) >= 4 and lev(t, u, 2) <= 2:
                return ('name', 0.8)
        for u in cont:
            if len(u) >= 4 and lev(t, u, 2) <= 2:
                return ('content', 0.3)
    return None

def score(qt, c, head, name, cont, idf, avglen):
    """BM25 + fuzzy fallback + head bonus. Strong = name/head hit or >=2 distinct terms."""
    s = 0.0
    mt = set()
    hit = False
    dl = sum(c.values())
    for t in qt:
        if t in c:
            tf = c[t]
            s += idf.get(t, 1.0) * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * dl / avglen))
            mt.add(t)
            if t in name:
                hit = True
    for t in qt:
        if t in mt:
            continue
        fk = fuzz(t, name, cont)
        if fk is None:
            continue
        k, w = fk
        s += w * idf.get(t, 1.0)
        mt.add(t)
        if k == 'name':
            hit = True
    if head and head in qt:
        s += 2.5
        mt.add(head)
        hit = True
    return s, mt, hit or len(mt) >= 2

def pname(content):
    for w in re.findall(r"[A-Za-z][A-Za-z']*", content or '')[1:]:
        if w[0].isupper() and w.lower() not in TW and len(w) > 1:
            return w
    return ''

def main():
    data, outp = load()
    req = data.get('request') or {}
    q = (req.get('query') or '').strip()
    ans = []
    if q:
        qt = sorted(set(t for t in toks(q) if t not in ST))
        events = data.get('events') or []
        byid = {e['id']: e for e in events}
        el = [e for e in events if elig(e, req)]
        if qt and el:
            # budget eviction: pinned facts + pinned open questions consume maxBeliefs first
            mb = (req.get('budget') or {}).get('maxBeliefs')
            if isinstance(mb, int):
                qs = req.get('scope') or []
                used = 0
                for e in events:
                    a = attrs(e)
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
                    wr(outp, [])
                    return
            fl = {e['id']: fields(e) for e in el}
            n = len(el)
            df = Counter()
            for c, _, _, _ in fl.values():
                for t in c:
                    df[t] += 1
            idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
            avglen = sum(sum(c.values()) for c, _, _, _ in fl.values()) / max(n, 1)
            raw = {}
            for e in el:
                c, head, name, cont = fl[e['id']]
                s, mt, st = score(qt, c, head, name, cont, idf, avglen)
                # conversation turns: a "which city" query is answered by a proper noun
                if e.get('role') != 'fact' and re.search(r'\b(city|town|place|country|live|lives|living|located|where)\b', q.lower()):
                    if pname(e.get('content') or ''):
                        s += 3.0
                        mt = mt | {'__place__'}
                        st = True
                raw[e['id']] = (s, mt, st)
            # supersession transfer: a superseded event's match flows to its live successor
            for e in events:
                tgt = attrs(e).get('superseded_by')
                if tgt and tgt in byid and byid[tgt] in el:
                    c, head, name, cont = fields(e)
                    s, _, st = score(qt, c, head, name, cont, idf, avglen)
                    if s > 0:
                        old, m, ost = raw[tgt]
                        raw[tgt] = (old + 0.9 * s, m, ost or st)
            # explaining-away: greedily pick, discount terms already covered
            covered = set()
            order = []
            pool = dict(raw)
            while pool and len(order) < 10:
                best, bs = None, -1.0
                for i, (s, m, st) in pool.items():
                    d = s
                    if covered and m:
                        d = s * (1 - 0.6 * len(m & covered) / len(m))
                    if d > bs:
                        best, bs = i, d
                if best is None or bs <= 0.5:
                    break
                order.append(best)
                covered |= pool[best][1]
                del pool[best]
            top = max(raw, key=lambda i: raw[i][0]) if raw else None
            if top and raw[top][0] >= 0.5 and raw[top][2]:
                ans = order
    wr(outp, ans)

if __name__ == '__main__':
    main()
