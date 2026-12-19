from datetime import date
import unittest
from urllib.error import URLError
from rates import Treasury, parse_observations


class TreasuryTest(unittest.TestCase):
    def test_parser_ignores_holidays_future_and_bad_rows(self):
        csv_data = ('observation_date,DGS10\n2026-12-16,4.90\n2026-12-17,4.99\n'
                    '2026-12-18,.\n2026-12-19,5.01\nnot-date,4.98\n2026-12-15,NaN\n')
        self.assertEqual(parse_observations(csv_data, date(2026,12,18)),
                         (('2026-12-17','4.99'),('2026-12-16','4.90')))

    def test_offline_is_labeled_and_no_fetch(self):
        def fail_if_called(_):
            self.fail('Offline mode made a network call.')
        s = Treasury(offline=True,fetch=fail_if_called).current()
        self.assertEqual((s['yield_percent'],s['status']),('4.99','offline'))

    def test_refresh_ttl_and_failure_keep_last_good_value(self):
        elapsed, attempts = [0], []
        def fetch(_):
            attempts.append(1)
            if len(attempts)>1:
                raise URLError('simulated outage')
            return (('2026-12-18','5.02'),('2026-12-17','4.99'))
        feed = Treasury(fetch=fetch, clock=lambda:elapsed[0])
        s = feed.current()
        self.assertEqual((s['yield_percent'],float(s['observation_change_bps']),s['status']),('5.02',3,'published'))
        elapsed[0]=899
        self.assertEqual(feed.current()['status'],'published')
        self.assertEqual(len(attempts),1)
        elapsed[0]=900
        s=feed.current()
        self.assertEqual((s['yield_percent'],s['status']),('5.02','cached'))
