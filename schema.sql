PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS bond (
    id TEXT PRIMARY KEY NOT NULL,
    issuer TEXT NOT NULL,
    par_usd INTEGER NOT NULL CHECK (par_usd > 0 AND par_usd % 1000 = 0),
    coupon_bps INTEGER NOT NULL CHECK (coupon_bps BETWEEN 0 AND 3000),
    maturity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cashflow (
    bond_id TEXT NOT NULL REFERENCES bond(id),
    due TEXT NOT NULL,
    principal_cents INTEGER NOT NULL CHECK (principal_cents >= 0),
    coupon_cents INTEGER NOT NULL CHECK (coupon_cents >= 0),
    PRIMARY KEY (bond_id, due)
);

CREATE INDEX IF NOT EXISTS cashflow_due_idx ON cashflow(due);
