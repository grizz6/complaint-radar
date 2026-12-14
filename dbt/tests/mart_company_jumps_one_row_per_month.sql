-- A company has one row per month. Returns a row only on failure.
select company, month_received, count(*) as copies
from {{ ref('mart_company_jumps') }}
group by company, month_received
having count(*) > 1
