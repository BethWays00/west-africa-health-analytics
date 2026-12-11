-- First and last observation per country and indicator, with the size of the move.
-- Percentage change is null when the first value is zero, rather than divided
-- into a meaningless infinity.
WITH bounds AS (
    SELECT
        country_code,
        indicator_code,
        MIN(year) AS first_year,
        MAX(year) AS last_year
    FROM observations
    GROUP BY country_code, indicator_code
)
SELECT
    b.country_code,
    b.indicator_code,
    b.first_year,
    f.value AS first_value,
    b.last_year,
    l.value AS last_value,
    (l.value - f.value) AS absolute_change,
    CASE
        WHEN f.value <> 0
        THEN ROUND((l.value - f.value) * 100.0 / f.value, 2)
    END AS pct_change
FROM bounds AS b
JOIN observations AS f
    ON f.country_code = b.country_code
    AND f.indicator_code = b.indicator_code
    AND f.year = b.first_year
JOIN observations AS l
    ON l.country_code = b.country_code
    AND l.indicator_code = b.indicator_code
    AND l.year = b.last_year
ORDER BY b.indicator_code, b.country_code;
