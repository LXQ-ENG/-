-- 茶序数据库迁移脚本（按版本顺序执行，可重复执行）
-- 用法：sqlite3 chaxu.db < sql/migrations.sql
-- 说明：CREATE TABLE IF NOT EXISTS / ADD COLUMN 需要应用层判断，这里只记录"目标结构"。

PRAGMA foreign_keys = ON;

-- ============ v1：核心业务 ============
CREATE TABLE IF NOT EXISTS products (
    sku TEXT PRIMARY KEY, name TEXT NOT NULL, price REAL NOT NULL,
    category TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS materials (
    material_id TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
    stock_qty REAL NOT NULL, safety_qty REAL NOT NULL);
CREATE TABLE IF NOT EXISTS recipe (
    sku TEXT NOT NULL, material_id TEXT NOT NULL, qty REAL NOT NULL,
    PRIMARY KEY (sku, material_id));
CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT, pickup_no TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'miniapp', status TEXT NOT NULL,
    amount REAL NOT NULL, created_at TEXT NOT NULL, paid_at TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS order_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
    sku TEXT NOT NULL, qty INTEGER NOT NULL, sugar TEXT NOT NULL,
    ice TEXT NOT NULL, toppings TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tasks (
    task_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
    seq_no INTEGER NOT NULL, priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
    finished_at TEXT);
CREATE TABLE IF NOT EXISTS calls (
    call_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
    pickup_no TEXT NOT NULL, called_at TEXT NOT NULL,
    repeated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- ============ v2：设备与边缘 ============
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY, device_type TEXT NOT NULL, version TEXT,
    status TEXT NOT NULL DEFAULT 'OFFLINE', last_seen TEXT, remote_addr TEXT);
CREATE TABLE IF NOT EXISTS device_outbox (
    cmd_id INTEGER PRIMARY KEY AUTOINCREMENT, target_type TEXT NOT NULL,
    device_id TEXT, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
    retries INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, sent_at TEXT);
CREATE TABLE IF NOT EXISTS device_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT,
    direction TEXT NOT NULL, line TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS edge_mutations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, op TEXT NOT NULL, entity TEXT NOT NULL,
    entity_id TEXT, payload TEXT NOT NULL, base_version INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PENDING', created_at TEXT NOT NULL,
    synced_at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS edge_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, mutation_id INTEGER NOT NULL,
    entity TEXT NOT NULL, entity_id TEXT, local_payload TEXT NOT NULL,
    remote_payload TEXT NOT NULL, local_version INTEGER NOT NULL,
    remote_version INTEGER NOT NULL, resolution TEXT NOT NULL DEFAULT 'UNRESOLVED',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entity_versions (
    entity TEXT NOT NULL, entity_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
    PRIMARY KEY (entity, entity_id));

-- ============ v3：会员/券/权限/审计 ============
CREATE TABLE IF NOT EXISTS members (
    member_id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL UNIQUE,
    nickname TEXT NOT NULL DEFAULT '', level TEXT NOT NULL DEFAULT 'NORMAL',
    points INTEGER NOT NULL DEFAULT 0, total_spent REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS member_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL,
    kind TEXT NOT NULL, points INTEGER NOT NULL DEFAULT 0,
    amount REAL NOT NULL DEFAULT 0, note TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coupon_templates (
    template_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
    value REAL NOT NULL, min_amount REAL NOT NULL DEFAULT 0,
    valid_days INTEGER NOT NULL DEFAULT 7, enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coupons (
    coupon_id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE,
    template_id TEXT NOT NULL, member_id INTEGER,
    status TEXT NOT NULL DEFAULT 'UNUSED', issued_at TEXT NOT NULL,
    expire_at TEXT NOT NULL, used_at TEXT, order_id INTEGER);
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL, salt TEXT NOT NULL, role TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '', action TEXT NOT NULL, entity TEXT NOT NULL,
    entity_id TEXT NOT NULL DEFAULT '', before TEXT NOT NULL DEFAULT '',
    after TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT 'OK', created_at TEXT NOT NULL);

-- ============ v4：支付/报表/通知/门店/预约/评价 ============
CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
    channel TEXT NOT NULL, amount REAL NOT NULL, status TEXT NOT NULL DEFAULT 'INIT',
    txn_id TEXT NOT NULL DEFAULT '', refunded REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, paid_at TEXT);
CREATE TABLE IF NOT EXISTS refunds (
    refund_id INTEGER PRIMARY KEY AUTOINCREMENT, payment_id INTEGER NOT NULL,
    amount REAL NOT NULL, reason TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS channel_bills (
    bill_id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL,
    bill_date TEXT NOT NULL, txn_id TEXT NOT NULL, amount REAL NOT NULL,
    order_ref TEXT NOT NULL DEFAULT '', imported_at TEXT NOT NULL,
    UNIQUE(channel, bill_date, txn_id));
CREATE TABLE IF NOT EXISTS report_daily (
    business_date TEXT PRIMARY KEY, revenue REAL NOT NULL, orders INTEGER NOT NULL,
    cups INTEGER NOT NULL, avg_wait REAL, p90_wait REAL,
    late_orders INTEGER NOT NULL DEFAULT 0, generated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS report_hourly (
    business_date TEXT NOT NULL, hour INTEGER NOT NULL, orders INTEGER NOT NULL,
    cups INTEGER NOT NULL, revenue REAL NOT NULL,
    PRIMARY KEY (business_date, hour));
CREATE TABLE IF NOT EXISTS report_product (
    business_date TEXT NOT NULL, sku TEXT NOT NULL, name TEXT NOT NULL,
    qty INTEGER NOT NULL, revenue REAL NOT NULL,
    PRIMARY KEY (business_date, sku));
CREATE TABLE IF NOT EXISTS notify_templates (
    code TEXT PRIMARY KEY, name TEXT NOT NULL, channel TEXT NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS notify_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL,
    target TEXT NOT NULL, code TEXT NOT NULL, title TEXT NOT NULL,
    body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
    retries INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
    sent_at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS notify_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, queue_id INTEGER, channel TEXT,
    target TEXT, body TEXT, result TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY, name TEXT NOT NULL, region TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '', capacity INTEGER NOT NULL DEFAULT 60,
    status TEXT NOT NULL DEFAULT 'OPEN', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS store_stock (
    store_id TEXT NOT NULL, material_id TEXT NOT NULL, qty REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL, PRIMARY KEY (store_id, material_id));
CREATE TABLE IF NOT EXISTS transfers (
    transfer_id INTEGER PRIMARY KEY AUTOINCREMENT, from_store TEXT NOT NULL,
    to_store TEXT NOT NULL, material_id TEXT NOT NULL, qty REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING', note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, approved_at TEXT, operator TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS reservation_slots (
    slot_id INTEGER PRIMARY KEY AUTOINCREMENT, store_id TEXT NOT NULL,
    day TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 10, booked INTEGER NOT NULL DEFAULT 0,
    UNIQUE(store_id, start_at));
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL,
    store_id TEXT NOT NULL, slot_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'BOOKED', note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, checked_in_at TEXT, cancelled_at TEXT);
CREATE TABLE IF NOT EXISTS feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER,
    store_id TEXT, sku TEXT, member_id INTEGER, rating INTEGER NOT NULL,
    tags TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_imports (
    import_id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL,
    checksum TEXT NOT NULL, business_date TEXT NOT NULL, total_rows INTEGER NOT NULL,
    imported INTEGER NOT NULL, skipped INTEGER NOT NULL, unmatched INTEGER NOT NULL,
    amount REAL NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_orders (
    legacy_no TEXT NOT NULL, business_date TEXT NOT NULL, order_id INTEGER NOT NULL,
    amount REAL NOT NULL, pay_method TEXT, raw_line TEXT, created_at TEXT NOT NULL,
    PRIMARY KEY (legacy_no, business_date));
CREATE TABLE IF NOT EXISTS metrics_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
    payload TEXT NOT NULL);

-- ============ 索引 ============
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_member ON orders(member_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, seq_no);
CREATE INDEX IF NOT EXISTS idx_coupons_member ON coupons(member_id, status);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(created_at);
CREATE INDEX IF NOT EXISTS idx_feedback_store ON feedback(store_id, created_at);
CREATE INDEX IF NOT EXISTS idx_outbox_status ON device_outbox(status, target_type);
