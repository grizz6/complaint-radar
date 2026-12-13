-- Complaints per company, month and product, for trend charts. Deposits come from the latest quarter
-- that ended by the close of that month, and are blank before the first quarter we have.

with monthly as (
    select
        complaints.*,
        cast(complaints.month_received + interval '1' month as date) as next_month
    from {{ ref('int_company_complaints') }} as complaints
    cross join {{ ref('int_reporting_period') }} as period
    where complaints.month_received < period.current_end
),

quarters as (
    select
        company,
        quarter_end,
        deposits_usd,
        lead(quarter_end) over (partition by company order by quarter_end) as next_quarter_end
    from {{ ref('int_company_quarters') }}
)

select
    monthly.company,
    monthly.month_received,
    monthly.product_category,
    monthly.complaints,
    cast(monthly.closed_complaints as bigint) as closed_complaints,
    cast(monthly.closed_on_time as bigint) as closed_on_time,
    cast(monthly.closed_with_relief as bigint) as closed_with_relief,
    cast(quarters.deposits_usd as bigint) as deposits_usd
from monthly
left join quarters
    on monthly.company = quarters.company
    and quarters.quarter_end < monthly.next_month
    and (quarters.next_quarter_end is null or quarters.next_quarter_end >= monthly.next_month)
