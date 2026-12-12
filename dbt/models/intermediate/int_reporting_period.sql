-- The comparison periods, as one row: the latest 12 complete months and the 12 months before them.
--
-- Complaints keep arriving for weeks after the day they were received. A month counts as complete
-- once 30 days have passed since it ended, so the newest months are left out until then.

with latest as (
    select
        max(date_received) as data_through,
        cast(
            date_trunc('month', max(date_received) - interval '30' day) as date
        ) as current_end
    from {{ ref('stg_complaints') }}
)

select
    data_through,
    cast(current_end - interval '24' month as date) as prior_start,
    cast(current_end - interval '12' month as date) as current_start,
    -- Exclusive: the first day after the period.
    current_end
from latest
