-- Share of recall events still open, by year of initiation.
SELECT CAST(substr(initiated, 1, 4) AS INTEGER) AS year,
       COUNT(*) AS recalls,
       AVG(closed IS NULL) AS open_share
FROM recurrence
WHERE initiated >= '2005-01-01'
GROUP BY 1
ORDER BY 1;
