from contextlib import closing
from datetime import date
from http.server import ThreadingHTTPServer
import json
import sqlite3
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from bondrun import AS_OF, Handler, coupon_dates, load_portfolio, open_schema, snapshot


class BondRunTest(unittest.TestCase):
    def test_all_windows_match_independent_cashflow_oracle(self):
        for days, expected in {30:(50_000_000,7_882_500),90:(235_000_000,13_372_500),
                               365:(470_000_000,26_375_000)}.items():
            with self.subTest(days=days):
                s = snapshot(days, -100)
                self.assertEqual((s['principal_cents'], s['coupon_cents']), expected)

    def test_issuer_concentration(self):
        self.assertEqual(snapshot()['issuers'][0], {'issuer':'Cobalt Rail','par_usd':1150000})

    def test_cutoff_inclusive_and_as_of_excluded(self):
        self.assertEqual([p['id'] for p in snapshot(30,0,date(2027,1,29))['maturities']], ['SIM-02'])
        self.assertEqual([p['id'] for p in snapshot(30,0,date(2027,2,28))['maturities']], ['SIM-03','SIM-04'])

    def test_signed_shock_changes_income_not_contract(self):
        a,b,c = (snapshot(90, bps) for bps in (-100,0,100))
        self.assertEqual([r['annual_income_delta_cents'] for r in (a,b,c)], [-2_350_000,0,2_350_000])
        self.assertEqual(a['monthly'], c['monthly'])

    def test_month_end_anchor(self):
        self.assertEqual(list(coupon_dates(date(2028,2,29),date(2027,2,28))),
                         [date(2028,2,29),date(2027,8,31)])

    def test_replay_and_atomic_rejection(self):
        row = dict(id='TEST',issuer='Example',par_usd='1000',coupon_bps='425',maturity='2027-01-01')
        with closing(sqlite3.connect(':memory:')) as db:
            open_schema(db)
            load_portfolio(db, [row], AS_OF)
            load_portfolio(db, [row], AS_OF)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM cashflow').fetchone()[0],1)
            other = dict(row, id='OTHER')
            with self.assertRaises(ValueError):
                load_portfolio(db,[other,other],AS_OF)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM bond').fetchone()[0],1)
            with self.assertRaises(ValueError):
                load_portfolio(db,[dict(row, par_usd='2000')],AS_OF)

    def test_http(self):
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
            thread = Thread(target=server.serve_forever,daemon=True)
            thread.start()
            url = f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(url+'/healthz',timeout=3) as res:
                    self.assertEqual(json.load(res)['status'],'ok')
                with urlopen(url+'/',timeout=3) as res:
                    self.assertIn(b'Monthly cash ladder',res.read())
                with urlopen(url+'/api/snapshot?days=30&shock=100',timeout=3) as res:
                    self.assertEqual(json.load(res)['annual_income_delta_cents'],500_000)
                for query, code in (('/?days=oops',400),('/missing',404)):
                    with self.assertRaises(HTTPError) as caught:
                        urlopen(url+query,timeout=3)
                    self.assertEqual(caught.exception.code,code)
                    caught.exception.close()
            finally:
                server.shutdown()
                thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
