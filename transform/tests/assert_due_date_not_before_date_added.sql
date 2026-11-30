-- Singular test: a query that returns the rows that break a rule.
-- The test passes when it returns no rows.
select cve_id, date_added, due_date
from {{ ref('stg_kev') }}
where due_date < date_added
