"""BondRun: a synthetic USD bullet bond maturity monitor."""
from argparse import ArgumentParser
from calendar import monthrange
from contextlib import closing
import csv
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit
from rates import Treasury

ROOT = Path(__file__).resolve().parent
AS_OF = date(2026, 12, 18)
HORIZONS = (30, 90, 365)
FIELDS = ('id', 'issuer', 'par_usd', 'coupon_bps', 'maturity')


def coupon_dates(maturity, as_of):
    """Walk backward six months at a time, anchored to original maturity."""
    if (maturity - as_of).days > 36600:
        raise ValueError('Maturity is more than 100 years away.')
    maturity_is_month_end = maturity.day == monthrange(maturity.year, maturity.month)[1]
    serial_month = maturity.year * 12 + maturity.month - 1
    while True:
        year, month_zero = divmod(serial_month, 12)
        month = month_zero + 1
        last_day = monthrange(year, month)[1]
        day = last_day if maturity_is_month_end else min(maturity.day, last_day)
        due = date(year, month, day)
        if due <= as_of:
            return
        yield due
        serial_month -= 6


def load_portfolio(db, rows, as_of):
    """Validate and load atomically; a replay replaces, never adds, cashflows."""
    seen = set()
    with db:
        for row in rows:
            key, issuer, raw_par, raw_coupon, raw_maturity = (row[f] for f in FIELDS)
            key, issuer = key.strip(), issuer.strip()
            par, coupon = int(raw_par), int(raw_coupon)
            maturity = date.fromisoformat(raw_maturity)
            if (not key or not issuer or key in seen or par <= 0 or par % 1000
                    or not 0 <= coupon <= 3000 or raw_maturity != maturity.isoformat()):
                raise ValueError('Malformed or duplicate position.')
            seen.add(key)
            position = key, issuer, par, coupon, maturity.isoformat()
            old = db.execute('SELECT * FROM bond WHERE id = ?', (key,)).fetchone()
            if old is not None and tuple(old) != position:
                raise ValueError('Conflicting position ID.')
            db.execute('INSERT INTO bond VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING', position)
            db.execute('DELETE FROM cashflow WHERE bond_id = ?', (key,))
            # Par dollars × bps / 10,000 × 100 cents / 2 semiannual payments.
            coupon_cents = par * coupon // 200
            for due in coupon_dates(maturity, as_of):
                principal_cents = par * 100 if due == maturity else 0
                db.execute('INSERT INTO cashflow VALUES (?,?,?,?)',
                           (key, due.isoformat(), principal_cents, coupon_cents))


def open_schema(db):
    db.row_factory = sqlite3.Row
    db.executescript((ROOT / 'schema.sql').read_text(encoding='utf-8'))


def snapshot(days=90, shock_bps=-100, as_of=AS_OF):
    if days not in HORIZONS or not -1000 <= shock_bps <= 1000:
        raise ValueError('Use 30, 90 or 365 days and a shock from -1000 to +1000 bps.')
    bounds = {'as_of': as_of.isoformat(), 'cutoff': (as_of + timedelta(days=days)).isoformat()}
    with closing(sqlite3.connect(':memory:')) as db:
        open_schema(db)
        with (ROOT / 'data/portfolio.csv').open(newline='', encoding='utf-8') as source:
            load_portfolio(db, csv.DictReader(source), as_of)
        monthly = [dict(row) for row in db.execute(
            (ROOT / 'report.sql').read_text(encoding='utf-8'), bounds)]
        positions = [dict(row) for row in db.execute('''
            SELECT id, issuer, par_usd, coupon_bps, maturity
            FROM bond
            WHERE maturity > :as_of AND maturity <= :cutoff
            ORDER BY maturity, id
        ''', bounds)]
        issuers = [dict(row) for row in db.execute('''
            SELECT issuer, SUM(par_usd) AS par_usd
            FROM bond
            WHERE maturity > :as_of AND maturity <= :cutoff
            GROUP BY issuer ORDER BY par_usd DESC, issuer
        ''', bounds)]
    principal = sum(row['principal_cents'] for row in monthly)
    coupons = sum(row['coupon_cents'] for row in monthly)
    return dict(bounds, days=days, shock_bps=shock_bps, principal_cents=principal,
                coupon_cents=coupons, annual_income_delta_cents=principal * shock_bps // 10000,
                monthly=monthly, maturities=positions, issuers=issuers)


def usd(cents):
    sign = '−' if cents < 0 else ''
    return f'{sign}$' + format(Decimal(abs(cents)) / 100, ',.2f')


def dashboard(s):
    treasury = s.get('treasury_10y')
    rate_card = ''
    if treasury:
        status = {
            'published': 'Published daily, not intraday',
            'cached': 'Cached: refresh unavailable',
            'offline': 'Offline sample',
        }[treasury['status']]
        change = treasury['observation_change_bps']
        move = f' · {Decimal(change):+.0f} bps vs. prior observation' if change is not None else ''
        rate_card = (f'<div class="card"><small>U.S. Treasury 10-year</small>'
                     f'<strong>{Decimal(treasury["yield_percent"]):.2f}%</strong>'
                     f'<small>{treasury["observation_date"]}{move}<br>{status} · '
                     f'<a href="{treasury["source"]}">FRED DGS10</a></small></div>')

    options = ''.join(f'<option value="{v}"{" selected" if v == s["days"] else ""}>{v} days</option>'
                      for v in HORIZONS)
    peak = max((r['principal_cents'] + r['coupon_cents'] for r in s['monthly']), default=1) or 1
    bars = []
    for row in s['monthly']:
        par, coupons = row['principal_cents'], row['coupon_cents']
        bars.append(f'<div class="bar"><span>{row["month"]}</span><div class="track">'
                    f'<i style="width:{100*par/peak:.4f}%"></i>'
                    f'<i class="coupon" style="width:{100*coupons/peak:.4f}%"></i></div>'
                    f'<b>{usd(par + coupons)}</b></div>')
    rows = ''.join(
        f'<tr><td>{escape(r["id"])}</td><td>{escape(r["issuer"])}</td><td>{r["maturity"]}</td>'
        f'<td>{r["coupon_bps"]/100:.2f}%</td><td>{usd(r["par_usd"]*100)}</td></tr>'
        for r in s['maturities'])
    issuer = s['issuers'][0] if s['issuers'] else None
    leading = (f'{escape(issuer["issuer"])} · {10000*issuer["par_usd"]/s["principal_cents"]:.1f}% of maturing principal'
               if issuer else 'No principal matures in this window.')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>BondRun | Fixed-income cash desk</title>
<style>
:root{{color-scheme:dark;font:16px system-ui;background:#0b1423;color:#e6edf9}}
*{{box-sizing:border-box}} body{{max-width:1050px;margin:auto;padding:32px 20px}}
h1{{font-size:clamp(3rem,9vw,5rem);letter-spacing:-.08em;line-height:1;margin:.22em 0}}
h2{{font-size:1.18rem}} p,small,label{{color:#b1c1d8}} .eyebrow{{color:#82ead6;letter-spacing:.14em;font-size:.78rem;font-weight:700}}
form,.panel,.card{{border:1px solid #34445d;background:#142036;border-radius:14px;padding:18px}}
form{{display:flex;align-items:end;flex-wrap:wrap;gap:14px;margin:24px 0 12px}} label{{display:grid;gap:6px;font-size:.84rem}}
input,select,button{{font:inherit;padding:8px;border:1px solid #536882;border-radius:7px}}
button{{background:#84ead6;color:#0c1423;font-weight:800;cursor:pointer}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:12px}}
.card strong{{display:block;font-size:1.55rem;margin:.35rem 0}}
.panel{{margin-top:16px}} .bar{{display:grid;grid-template-columns:65px minmax(35px,1fr) auto;gap:10px;align-items:center;margin:10px 0;font-size:.8rem}}
.track{{height:10px;background:#23334b;display:flex;border-radius:8px;overflow:hidden}} .track i{{background:#84ead6}} .track .coupon{{background:#f3b674}}
.scroll{{overflow-x:auto}} table{{border-collapse:collapse;width:100%;min-width:430px}}
th,td{{text-align:left;padding:10px 6px;border-bottom:1px solid #33445e;white-space:nowrap}}
footer{{margin:24px 0}} a{{color:#84ead6}}
</style><body><main>
<div class="eyebrow">FIXED-INCOME CASH DESK · SYNTHETIC PORTFOLIO</div><h1>BondRun</h1>
<p>See when cash comes back, who owes it, and how a rate shock changes reinvestment income.</p>
<form><label>Horizon<select name="days">{options}</select></label>
<label>Reinvestment shock (bps)<input type="number" name="shock" min="-1000" max="1000" value="{s["shock_bps"]}"></label><button>Run scenario</button></form>
<small>Cashflows after {s["as_of"]} through {s["cutoff"]}, including the cutoff date.</small>
<div class="cards">{rate_card}
<div class="card"><small>Scheduled principal</small><strong>{usd(s["principal_cents"])}</strong><small>Face amount at maturity</small></div>
<div class="card"><small>Scheduled coupons</small><strong>{usd(s["coupon_cents"])}</strong><small>All scheduled coupons in this window</small></div>
<div class="card"><small>Annual income impact</small><strong>{usd(s["annual_income_delta_cents"])}</strong><small>After reinvesting maturing principal</small></div></div>
<section class="panel"><h2>Monthly cash ladder</h2><small>Mint = principal · amber = coupons</small>{''.join(bars) or '<p>No scheduled cashflows.</p>'}</section>
<section class="panel"><h2>Maturity schedule</h2><p>Largest issuer: {leading}</p>
<div class="scroll"><table><thead><tr><th>ID</th><th>Issuer</th><th>Maturity</th><th>Coupon</th><th>Principal</th></tr></thead><tbody>{rows}</tbody></table></div></section>
<footer><small>No live positions, pricing, defaults, or taxes. <a href="/api/snapshot?days={s["days"]}&amp;shock={s["shock_bps"]}">See the JSON</a></small></footer>
</main></body></html>'''


class Handler(BaseHTTPRequestHandler):
    treasury = None

    def do_GET(self):
        route = urlsplit(self.path)
        if route.path == '/healthz':
            return self.reply(200, 'application/json', '{"status":"ok"}')
        if route.path not in ('/', '/api/snapshot'):
            return self.reply(404, 'text/plain', 'Not found')
        query = parse_qs(route.query, keep_blank_values=True)
        try:
            s = snapshot(int(query.get('days', ['90'])[0]), int(query.get('shock', ['-100'])[0]))
        except ValueError:
            return self.reply(400, 'application/json', '{"error":"Use 30, 90 or 365 days and -1000 to 1000 bps."}')
        if self.treasury is not None:
            s['treasury_10y'] = self.treasury.current()
        if route.path == '/api/snapshot':
            return self.reply(200, 'application/json', json.dumps(s))
        return self.reply(200, 'text/html', dashboard(s))

    def reply(self, status, media_type, body):
        data = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', media_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--host', default='127.0.0.1')
    cli.add_argument('--port', default=8000, type=int)
    cli.add_argument('--offline', action='store_true', help='Use a labeled offline Treasury sample.')
    args = cli.parse_args()
    Handler.treasury = Treasury(offline=args.offline)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        print(f'BondRun listening on http://{args.host}:{server.server_port}', flush=True)
        server.serve_forever()
