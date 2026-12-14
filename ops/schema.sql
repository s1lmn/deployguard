-- P0: expand only. Never lower a schema version in a rollback.
CREATE TABLE IF NOT EXISTS lab_schema (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  version integer NOT NULL CHECK (version > 0)
);
INSERT INTO lab_schema(version) VALUES (1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS orders (
  id integer PRIMARY KEY CHECK (id > 0),
  sku integer NOT NULL,
  cents integer NOT NULL CHECK (cents > 0)
);
INSERT INTO orders(id, sku, cents)
SELECT n, 1 + n % 32, 100 + ((13 * n) % 50000)
FROM generate_series(1,10000) AS n
WHERE NOT EXISTS (SELECT 1 FROM orders);
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON orders,lab_schema FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO dg_reader;
GRANT SELECT ON orders,lab_schema TO dg_reader;
