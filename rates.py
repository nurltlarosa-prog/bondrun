"""Published market context, separate from BondRun's synthetic cashflows."""
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import StringIO
from threading import Lock
from time import monotonic
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

SOURCE = 'https://fred.stlouisfed.org/series/DGS10'
CSV_URL = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
# Verified published values, kept solely as a dated offline sample.
SAMPLE = (('2026-12-17', '4.99'), ('2026-12-16', '4.90'))


def parse_observations(csv_text, today):
    rows = {}
    for row in csv.DictReader(StringIO(csv_text)):
        day = row.get('observation_date') or row.get('DATE')
        try:
            observed = date.fromisoformat(day or '')
            pct = Decimal(row.get('DGS10') or '')
        except (ValueError, InvalidOperation):
            continue
        if observed <= today and pct.is_finite() and -10 <= pct <= 30:
            rows[observed] = str(pct)
    if not rows:
        raise ValueError('No usable DGS10 observations.')
    return tuple((day.isoformat(), rows[day]) for day in sorted(rows, reverse=True)[:5])


def fetch_observations(today):
    url = CSV_URL + '?' + urlencode({'id':'DGS10', 'cosd':(today - timedelta(days=45)).isoformat()})
    with urlopen(url, timeout=3) as response:
        return parse_observations(response.read(65536).decode('utf-8-sig'), today)


class Treasury:
    """Refresh at most every 15 minutes; label offline or failed-refresh data."""
    def __init__(self, offline=False, fetch=fetch_observations, today=date.today, clock=monotonic):
        self.offline, self.fetch, self.today, self.clock = offline, fetch, today, clock
        self.lock, self.checked_at, self.live = Lock(), None, False
        self.observations = SAMPLE

    def current(self):
        with self.lock:
            today, current = self.today(), self.clock()
            if not self.offline and (self.checked_at is None or current - self.checked_at >= 900):
                self.checked_at = current
                try:
                    values = self.fetch(today)
                    if not values or values[0][0] < self.observations[0][0]:
                        raise ValueError('Source returned an older observation.')
                    self.observations, self.live = values, True
                except (URLError, OSError, ValueError):
                    self.live = False
            observed, value = self.observations[0]
            change = (Decimal(value) - Decimal(self.observations[1][1])) * 100 if len(self.observations) > 1 else None
            return {
                'series': 'DGS10',
                'source': SOURCE,
                'observation_date': observed,
                'yield_percent': value,
                'observation_change_bps': str(change) if change is not None else None,
                'status': 'published' if self.live else ('offline' if self.offline else 'cached'),
            }
