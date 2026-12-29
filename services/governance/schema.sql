-- Owned by the database administrator. The runtime can only append operator events.
CREATE SCHEMA IF NOT EXISTS meridian_gov;
REVOKE ALL ON SCHEMA meridian_gov FROM PUBLIC;
SET search_path = meridian_gov, pg_catalog;

CREATE TABLE IF NOT EXISTS ticket (
    code text PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('price','match','other')),
    feedback text NOT NULL, channel text NOT NULL, region text NOT NULL,
    inside_sku text NOT NULL, outside_sku text NOT NULL,
    origin text NOT NULL, dimensions jsonb NOT NULL,
    source_at text NOT NULL, annotations jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS quote (
    ticket text REFERENCES ticket, sku text NOT NULL, region text NOT NULL,
    stage text NOT NULL CHECK(stage IN ('feedback','updated')),
    tier text NOT NULL, terms jsonb NOT NULL, valid_from timestamptz NOT NULL, known_at timestamptz NOT NULL,
    PRIMARY KEY(ticket,sku,region,stage,tier,known_at)
);
CREATE TABLE IF NOT EXISTS precedent (
    ticket text REFERENCES ticket, ordinal integer NOT NULL, evidence text NOT NULL UNIQUE,
    valid_from timestamptz NOT NULL, known_at timestamptz NOT NULL,
    decision text NOT NULL, PRIMARY KEY(ticket,ordinal)
);
CREATE TABLE IF NOT EXISTS review (
    tenant text NOT NULL, principal bigint NOT NULL, ticket text REFERENCES ticket,
    seq integer NOT NULL, operation text NOT NULL, reason text NOT NULL, created timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(tenant,principal,ticket,seq)
);
CREATE TABLE IF NOT EXISTS concept (
    ref text PRIMARY KEY, parent_ref text NOT NULL, title text NOT NULL,
    kind text NOT NULL, roles text[] NOT NULL, digest text NOT NULL, body text NOT NULL,
    revision text NOT NULL, origin text NOT NULL
);
CREATE TABLE IF NOT EXISTS trial (code text PRIMARY KEY, input jsonb NOT NULL, expected text);

-- Project the warehouse, never export buyer identifiers or raw review text.
CREATE OR REPLACE VIEW order_line AS
SELECT l.line_id,l.ordered_at,l.sku_id,l.store_id,l.channel_id,l.tier,l.qty,l.unit_price,l.captured,l.discount,l.refunded,l.net,
       s.sku_spec,s.brand,s.category_l2,c.channel_name,h.store_name
FROM cn.dwd_line l JOIN cn.dim_sku s USING(sku_id)
JOIN cn.dim_channel c USING(channel_id) JOIN cn.dim_store h USING(store_id);
CREATE OR REPLACE VIEW funding AS
SELECT l.line_id,l.ordered_at,l.sku_id,l.store_id,l.channel_id,l.tier,c.funder,sum(d.discount) AS discount
FROM cn.ods_discount d JOIN cn.dwd_line l USING(line_id) JOIN cn.dim_campaign c USING(campaign_id)
GROUP BY 1,2,3,4,5,6,7;
CREATE OR REPLACE VIEW claim AS
SELECT c.claim_id,c.line_id,c.requested_at,c.reason,c.claim_status,c.requested_amount,
       r.refund_id,r.refund_status,r.refunded_at,r.refund_amount
FROM cn.ods_claim c LEFT JOIN cn.ods_refund r USING(claim_id);
CREATE OR REPLACE VIEW delivery AS
SELECT ordered_at,state,delivered_at,estimated_at,review_avg FROM br.dwd_order;
GRANT CONNECT ON DATABASE ecommerce_bench_v1 TO meridian_facts;
GRANT USAGE ON SCHEMA meridian_gov TO meridian_facts;
GRANT SELECT ON ALL TABLES IN SCHEMA meridian_gov TO meridian_facts;
GRANT INSERT ON review TO meridian_facts;
ALTER ROLE meridian_facts IN DATABASE ecommerce_bench_v1 SET search_path = meridian_gov, pg_catalog;
ALTER ROLE meridian_facts IN DATABASE ecommerce_bench_v1 SET statement_timeout = '5s';
