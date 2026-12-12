-- Attaching deposits must neither drop nor repeat complaints. Returns a row only on failure.
select expected, actual
from (
    select
        (
            select sum(complaints.complaints)
            from {{ ref('int_company_complaints') }} as complaints
            cross join {{ ref('int_reporting_period') }} as period
            where complaints.month_received < period.current_end
        ) as expected,
        (select sum(complaints) from {{ ref('mart_company_monthly') }}) as actual
) as totals
where expected <> actual
