#!/usr/bin/env python3
"""Stock, price and basic/extended class for every BOM line. Plain Python, needs network.

  python3 gen/check_stock.py            -> build/stock.json, prints a table

Two public indexes, asked by part number only:
  jlcsearch.tscircuit.com   JLCPCB's assembly library (stock, price breaks, basic flag).
                            Its search finds a part by manufacturer number, and only
                            then returns a stock figure; for some parts it finds nothing.
  easyeda.com product API   LCSC's shelf (stock, unit price) and the JLCPCB part class.
A part with no figure from either is reported as such, never as in stock.
"""
import json, subprocess, sys, time, urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from design import ROOT, PARTS

CACHE = ROOT / 'build/easyeda'; CACHE.mkdir(parents=True, exist_ok=True)


def curl(url):
    for attempt in range(3):
        out = subprocess.run(['curl', '-s', '-m', '30', url], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
        try: return json.loads(out)
        except Exception: time.sleep(1.5 * (attempt + 1))
    return {}


def jlc(mpn, lcsc):
    for term in (mpn, mpn.split('(')[0], mpn.rsplit('-', 1)[0] if mpn.count('-') > 1 else mpn):
        d = curl('https://jlcsearch.tscircuit.com/components/list.json?full=true&search=' + urllib.parse.quote(term))
        for c in d.get('components', []):
            if f'C{c.get("lcsc")}' == lcsc: return c
        time.sleep(0.5)
    d = curl('https://jlcsearch.tscircuit.com/api/search?limit=3&q=' + lcsc)
    for c in d.get('components', []):
        if f'C{c.get("lcsc")}' == lcsc: return c
    return {}


def easyeda(lcsc):
    f = CACHE / f'{lcsc}.json'
    if not f.exists() or '--fresh' in sys.argv:
        for attempt in range(3):       # the API refuses after about 20 quick requests; it clears in under a minute
            d = curl(f'https://easyeda.com/api/products/{lcsc}/components?version=6.4.19.5')
            if d.get('result'): f.write_text(json.dumps(d)); break
            time.sleep(45)
        time.sleep(3.0)
    try: r = json.loads(f.read_text())['result']
    except Exception: return {}
    return dict(stock=(r.get('lcsc') or {}).get('stock'), price=(r.get('lcsc') or {}).get('price'),
                cls=r['dataStr']['head'].get('c_para', {}).get('JLCPCB Part Class'), title=r.get('title'))


def first_price(p):
    if isinstance(p, (int, float)): return float(p)
    try: return float(str(p).split(',')[0].split(':')[1])
    except Exception: return None


def main():
    lines = {}
    for p in PARTS:
        if p['lcsc']: lines.setdefault(p['lcsc'], dict(mpn=p['mpn'], refs=[]))['refs'].append(p['ref'])
    out = {}
    for lcsc, v in sorted(lines.items(), key=lambda kv: kv[1]['refs'][0]):
        j = jlc(v['mpn'], lcsc); e = easyeda(lcsc)
        basic = j.get('is_basic') if j else None
        cls = 'basic' if basic or (e.get('cls') or '').startswith('Basic') else ('extended' if (j or e) else 'unknown')
        if j.get('is_preferred') and cls != 'basic': cls = 'extended (preferred)'
        out[lcsc] = dict(mpn=v['mpn'], refs=v['refs'], qty=len(v['refs']), cls=cls, jlc_stock=j.get('stock'),
                         jlc_price=first_price(j.get('price')), lcsc_stock=e.get('stock'), lcsc_price=e.get('price'),
                         index_mpn=j.get('mfr') or e.get('title'))
        o = out[lcsc]
        print(f'{lcsc:10} {v["mpn"][:24]:24} x{o["qty"]:<2} {cls:20} JLC stock {str(o["jlc_stock"]):>9}  ${str(o["jlc_price"]):8} '
              f'LCSC stock {str(o["lcsc_stock"]):>8}  ${str(o["lcsc_price"]):8} {"" if o["index_mpn"] else "NOT FOUND IN EITHER INDEX"}')
    import datetime
    (ROOT / 'build/stock.json').write_text(json.dumps(dict(checked=datetime.date.today().isoformat(), parts=out), indent=1))


if __name__ == '__main__':
    main()
