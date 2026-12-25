CREATE TABLE customers AS
SELECT a.customer_id, a.signed_up, r.region
FROM raw_accounts AS a
LEFT JOIN raw_regions AS r ON a.country = r.country
WHERE a.deleted_at IS NULL
