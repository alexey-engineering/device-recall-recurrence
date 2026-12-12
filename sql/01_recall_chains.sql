-- One row per recall event x manufacturer x product code ("chain link"),
-- with the next recall in the same chain after (a) closure and (b) initiation.
DROP TABLE IF EXISTS root_cause_group;
CREATE TABLE root_cause_group AS
SELECT DISTINCT root_cause_description AS cause,
  CASE
    WHEN root_cause_description LIKE '%software%' THEN 'Software'
    WHEN root_cause_description LIKE '%label%' OR root_cause_description LIKE '%packag%'
      OR root_cause_description = 'Incorrect or no expiration date' THEN 'Etiquetado y empaque'
    WHEN root_cause_description IN ('Device Design','Component design/selection') THEN 'Diseño'
    WHEN root_cause_description LIKE '%material%' OR root_cause_description LIKE '%component%'
      OR root_cause_description = 'Vendor change control' THEN 'Materiales y componentes'
    WHEN root_cause_description IN ('Process control','Process design','Process change control',
      'Employee error','Equipment maintenance','Environmental control','Storage',
      'Reprocessing Controls','Finished device change control') THEN 'Proceso de fabricación'
    ELSE 'Otra o sin determinar'
  END AS cause_group
FROM raw_recall WHERE root_cause_description IS NOT NULL;

DROP TABLE IF EXISTS chain_link;
CREATE TABLE chain_link AS
WITH cause_votes AS (
  SELECT r.res_event_number, r.product_code, g.cause_group,
    ROW_NUMBER() OVER (PARTITION BY r.res_event_number, r.product_code
                       ORDER BY COUNT(*) DESC, g.cause_group) AS rk
  FROM raw_recall r JOIN root_cause_group g ON g.cause = r.root_cause_description
  GROUP BY 1, 2, 3
), severity AS (
  SELECT recall_number,
    CASE classification WHEN 'Class I' THEN 1 WHEN 'Class II' THEN 2 WHEN 'Class III' THEN 3 END AS sev
  FROM raw_enforcement
), links AS (
  SELECT r.firm_fei_number AS fei, r.product_code, r.res_event_number AS event_id,
    MIN(r.event_date_initiated) AS initiated,
    CASE WHEN SUM(r.event_date_terminated IS NULL) = 0 THEN MAX(r.event_date_terminated) END AS closed,
    MIN(s.sev) AS severity, COUNT(*) AS products
  FROM raw_recall r LEFT JOIN severity s ON s.recall_number = r.product_res_number
  WHERE r.firm_fei_number IS NOT NULL
  GROUP BY 1, 2, 3
)
SELECT l.*, c.device_name, c.medical_specialty_description AS specialty,
  COALESCE(v.cause_group, 'Otra o sin determinar') AS cause_group
FROM links l
JOIN raw_classification c ON c.product_code = l.product_code   -- drops null/invalid codes
LEFT JOIN cause_votes v ON v.res_event_number = l.event_id AND v.product_code = l.product_code AND v.rk = 1;
CREATE INDEX ix_chain ON chain_link (fei, product_code, initiated);

DROP TABLE IF EXISTS recurrence;
CREATE TABLE recurrence AS
SELECT a.*,
  (SELECT MIN(b.initiated) FROM chain_link b WHERE b.fei = a.fei
     AND b.product_code = a.product_code AND b.initiated > a.closed) AS next_after_close,
  (SELECT MIN(b.initiated) FROM chain_link b WHERE b.fei = a.fei
     AND b.product_code = a.product_code AND b.initiated > a.initiated) AS next_after_start,
  (SELECT MIN(b.initiated) FROM chain_link b WHERE b.fei = a.fei AND b.cause_group = a.cause_group
     AND b.product_code = a.product_code AND b.initiated > a.closed) AS next_same_cause,
  ROW_NUMBER() OVER (PARTITION BY a.fei, a.product_code ORDER BY a.initiated, a.event_id) AS link_no
FROM chain_link a;
