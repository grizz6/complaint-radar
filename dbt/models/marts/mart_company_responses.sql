-- How each company handled the complaints it closed, over the latest 12 complete months.
-- The CFPB publishes whether an answer was on time, but not how many days it took.

select
    complaints.company,
    cast(sum(complaints.complaints) as bigint) as complaints,
    cast(sum(complaints.closed_complaints) as bigint) as closed_complaints,
    round(
        1e2 * sum(complaints.closed_on_time) / nullif(sum(complaints.closed_complaints), 0), 2
    ) as on_time_pct,
    round(
        1e2 * sum(complaints.closed_with_relief) / nullif(sum(complaints.closed_complaints), 0), 1
    ) as relief_pct
from {{ ref('int_company_complaints') }} as complaints
cross join {{ ref('int_reporting_period') }} as period
where
    complaints.month_received >= period.current_start
    and complaints.month_received < period.current_end
group by complaints.company
