-- 茶序报表视图：供 BI/运维查询，避免在应用层拼复杂 SQL
-- 使用：sqlite3 chaxu.db < sql/views.sql

DROP VIEW IF EXISTS v_order_detail;
CREATE VIEW v_order_detail AS
SELECT o.order_id,
       o.pickup_no,
       o.channel,
       o.status,
       o.amount,
       o.created_at,
       o.paid_at,
       o.done_at,
       (julianday(o.done_at) - julianday(o.created_at)) * 24 * 60 AS wait_minutes,
       (SELECT COALESCE(SUM(i.qty), 0) FROM order_items i
         WHERE i.order_id = o.order_id) AS cups
FROM orders o;

DROP VIEW IF EXISTS v_daily_sales;
CREATE VIEW v_daily_sales AS
SELECT substr(created_at, 1, 10) AS business_date,
       COUNT(*)                                   AS orders,
       ROUND(SUM(amount), 2)                      AS revenue,
       ROUND(AVG(amount), 2)                      AS avg_ticket,
       SUM(CASE WHEN status = 'DONE' THEN 1 ELSE 0 END) AS done_orders
FROM orders
WHERE status IN ('MAKING', 'READY', 'DONE')
GROUP BY substr(created_at, 1, 10);

DROP VIEW IF EXISTS v_hourly_sales;
CREATE VIEW v_hourly_sales AS
SELECT substr(created_at, 1, 10)           AS business_date,
       CAST(substr(created_at, 12, 2) AS INTEGER) AS hour,
       COUNT(*)                            AS orders,
       ROUND(SUM(amount), 2)               AS revenue
FROM orders
WHERE status IN ('MAKING', 'READY', 'DONE')
GROUP BY business_date, hour;

DROP VIEW IF EXISTS v_product_mix;
CREATE VIEW v_product_mix AS
SELECT substr(o.created_at, 1, 10) AS business_date,
       i.sku,
       p.name,
       SUM(i.qty)                 AS qty,
       ROUND(SUM(i.qty * p.price), 2) AS revenue
FROM order_items i
JOIN orders o   ON o.order_id = i.order_id
JOIN products p ON p.sku = i.sku
WHERE o.status IN ('MAKING', 'READY', 'DONE')
GROUP BY business_date, i.sku;

DROP VIEW IF EXISTS v_late_orders;
CREATE VIEW v_late_orders AS
SELECT order_id, pickup_no, wait_minutes
FROM v_order_detail
WHERE wait_minutes IS NOT NULL AND wait_minutes > 15
ORDER BY wait_minutes DESC;

DROP VIEW IF EXISTS v_material_risk;
CREATE VIEW v_material_risk AS
SELECT m.material_id,
       m.name,
       m.stock_qty,
       m.safety_qty,
       ROUND(m.stock_qty - m.safety_qty, 2) AS gap,
       CASE WHEN m.stock_qty < m.safety_qty THEN 'LOW' ELSE 'OK' END AS risk
FROM materials m
ORDER BY gap ASC;
