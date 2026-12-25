WITH customer_counts AS (
  SELECT region, COUNT(*) AS customers
  FROM customers
  GROUP BY region
)
SELECT r.region, c.customers, SUM(r.revenue) AS revenue
FROM revenue AS r
JOIN customer_counts AS c ON r.region = c.region
WHERE r.order_date >= '2026-01-01'
GROUP BY r.region, c.customers
