-- How much of the possible record is actually present, per indicator.
-- This is the table that makes the gaps in the data honest instead of hidden.
-- Numerator and denominator describe the same population: the two aggregates
-- (World, Sub-Saharan Africa) are excluded from both, otherwise a completeness
-- figure can exceed 100%. The year span comes from the data, so widening the
-- study window needs no edit here.
WITH span AS (
    SELECT (MAX(year) - MIN(year) + 1) AS years FROM observations
),
subjects AS (
    SELECT country_code FROM countries WHERE role <> 'aggregate'
)
SELECT
    i.indicator_code,
    i.indicator_name,
    i.source,
    COUNT(DISTINCT o.country_code) AS countries,
    COUNT(o.value) AS observations,
    MIN(o.year) AS first_year,
    MAX(o.year) AS last_year,
    ROUND(
        COUNT(o.value) * 100.0
        / ((SELECT COUNT(*) FROM subjects) * (SELECT years FROM span)),
        1
    ) AS pct_of_possible
FROM indicators AS i
LEFT JOIN observations AS o
    ON o.indicator_code = i.indicator_code
    AND o.country_code IN (SELECT country_code FROM subjects)
GROUP BY i.indicator_code, i.indicator_name, i.source
ORDER BY pct_of_possible;
