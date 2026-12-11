-- The most recent observation for every country and indicator.
-- "Latest" is per indicator, because reporting years differ between sources.
WITH ranked AS (
    SELECT
        o.country_code,
        o.indicator_code,
        o.year,
        o.value,
        ROW_NUMBER() OVER (
            PARTITION BY o.country_code, o.indicator_code
            ORDER BY o.year DESC
        ) AS position
    FROM observations AS o
)
SELECT country_code, indicator_code, year, value
FROM ranked
WHERE position = 1
ORDER BY indicator_code, country_code;
