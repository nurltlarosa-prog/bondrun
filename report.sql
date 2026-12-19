-- ISO dates sort chronologically. Exclude the snapshot date, include the cutoff.
SELECT
    substr(due, 1, 7) AS month,
    SUM(principal_cents) AS principal_cents,
    SUM(coupon_cents) AS coupon_cents
FROM cashflow
WHERE due > :as_of AND due <= :cutoff
GROUP BY month
ORDER BY month;
