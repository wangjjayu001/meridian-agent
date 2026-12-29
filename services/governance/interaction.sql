BEGIN;
SET LOCAL search_path=meridian_gov, pg_catalog;
ALTER TABLE review ADD COLUMN IF NOT EXISTS session_ref text;
-- Select an unambiguous anchor. Refund expansion must not multiply the peer cohort.
CREATE OR REPLACE VIEW claim_anchor AS
SELECT c.claim_id, min(c.line_id) AS line_id, min(c.requested_at) AS cutoff,
       min(c.reason) AS reason, count(*) AS records, min(l.sku_id) AS sku_id,
       min(l.store_id) AS store_id, min(l.channel_name) AS channel_name
FROM claim c JOIN order_line l USING(line_id)
GROUP BY c.claim_id;
GRANT SELECT ON claim_anchor TO meridian_facts;
COMMIT;
