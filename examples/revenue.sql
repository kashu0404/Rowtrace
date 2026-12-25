WITH paid AS (
  SELECT order_id, customer_id, amount, order_date
  FROM raw_orders
  WHERE status = 'paid'
    AND is_test = FALSE
)
SELECT c.region, p.order_date, SUM(p.amount) AS revenue
FROM paid AS p
JOIN customers AS c ON p.customer_id = c.customer_id
GROUP BY c.region, p.order_date