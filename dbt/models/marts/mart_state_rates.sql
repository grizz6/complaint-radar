-- Complaints per 100,000 residents by state and product, over the latest 12 complete months, with
-- the change from the 12 months before. Covers every company, not only the matched ones.

with counts as (
    select
        complaints.state_code,
        complaints.product_category,
        sum(
            case when complaints.month_received >= period.current_start then 1 else 0 end
        ) as complaints,
        sum(
            case when complaints.month_received < period.current_start then 1 else 0 end
        ) as prior_complaints
    from {{ ref('stg_complaints') }} as complaints
    cross join {{ ref('int_reporting_period') }} as period
    where
        complaints.month_received >= period.prior_start
        and complaints.month_received < period.current_end
    group by complaints.state_code, complaints.product_category
)

select
    states.state_code,
    states.state_name,
    states.population,
    counts.product_category,
    cast(counts.complaints as bigint) as complaints,
    cast(counts.prior_complaints as bigint) as prior_complaints,
    round(1e5 * counts.complaints / states.population, 1) as per_100k_residents,
    round(
        1e2 * counts.complaints / nullif(counts.prior_complaints, 0) - 100, 1
    ) as change_pct
from counts
inner join {{ ref('stg_states') }} as states on counts.state_code = states.state_code
