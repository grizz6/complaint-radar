-- One row per company and size measure: complaints in the latest 12 complete months, the company's
-- size, the rate between them, and how the rate changed from the 12 months before.
--
-- all_per_billion_deposits      every complaint, per $1 billion in deposits
-- checking_per_billion_deposits checking and savings complaints, per $1 billion in deposits
-- mortgage_per_1000_loans       mortgage complaints, per 1,000 home loans originated
--
-- The first mixes businesses: card lenders hold few deposits for their number of customers. The other
-- two compare complaints with the same line of business.

with period as (
    select * from {{ ref('int_reporting_period') }}
),

measures as (
    select * from (
        values
        ('all_per_billion_deposits', 'deposits', cast(null as varchar)),
        ('checking_per_billion_deposits', 'deposits', 'Checking or savings account'),
        ('mortgage_per_1000_loans', 'loans', 'Mortgage')
    ) as definitions (measure, size_type, only_category)
),

monthly_counts as (
    select
        complaints.company,
        measures.measure,
        measures.size_type,
        complaints.month_received >= period.current_start as is_current,
        complaints.month_received,
        sum(complaints.complaints) as complaints
    from {{ ref('int_company_complaints') }} as complaints
    cross join period
    inner join measures
        on measures.only_category is null or complaints.product_category = measures.only_category
    where
        complaints.month_received >= period.prior_start
        and complaints.month_received < period.current_end
    group by
        complaints.company,
        measures.measure,
        measures.size_type,
        complaints.month_received >= period.current_start,
        complaints.month_received
),

complaint_counts as (
    select
        company,
        measure,
        size_type,
        sum(case when is_current then complaints else 0 end) as complaints,
        sum(case when is_current then 0 else complaints end) as prior_complaints,
        max(case when is_current then complaints end) as busiest_month,
        max(case when is_current then null else complaints end) as prior_busiest_month
    from monthly_counts
    group by company, measure, size_type
),

-- Average of the quarter-ends inside each period, so growth during the year is not ignored.
deposits as (
    select
        quarters.company,
        'deposits' as size_type,
        avg(case when quarters.quarter_end >= period.current_start then quarters.deposits_usd end)
        / 1e9 as size_units,
        avg(case when quarters.quarter_end < period.current_start then quarters.deposits_usd end)
        / 1e9 as prior_size_units
    from {{ ref('int_company_quarters') }} as quarters
    cross join period
    where quarters.quarter_end >= period.prior_start and quarters.quarter_end < period.current_end
    group by quarters.company
),

-- Mortgage data is yearly and published months later, so both periods use the newest two years.
latest_mortgage_year as (
    select max(activity_year) as latest_year from {{ ref('int_company_mortgages') }}
),

loans as (
    select
        mortgages.company,
        'loans' as size_type,
        sum(case when mortgages.activity_year = latest.latest_year then mortgages.originations end)
        / 1e3 as size_units,
        sum(case when mortgages.activity_year = latest.latest_year - 1 then mortgages.originations end)
        / 1e3 as prior_size_units
    from {{ ref('int_company_mortgages') }} as mortgages
    cross join latest_mortgage_year as latest
    group by mortgages.company
),

sizes as (
    select * from deposits
    union all
    select * from loans
),

rates as (
    select
        counts.company,
        counts.measure,
        counts.complaints,
        counts.prior_complaints,
        sizes.size_units,
        sizes.prior_size_units,
        counts.complaints / nullif(sizes.size_units, 0) as rate,
        counts.prior_complaints / nullif(sizes.prior_size_units, 0) as prior_rate,
        -- An even year puts about 8% of complaints in each month. One month holding a quarter or
        -- more means a single event is driving the comparison.
        coalesce(counts.busiest_month >= 0.25 * counts.complaints, false)
        or coalesce(counts.prior_busiest_month >= 0.25 * counts.prior_complaints, false)
            as has_spike_month,
        case
            when exclusions.exclusion_reason is not null then exclusions.exclusion_reason
            when counts.complaints < 100 then 'Fewer than 100 complaints in the period'
            when sizes.size_units < 1 then 'Too small to compare'
        end as not_ranked_reason
    from complaint_counts as counts
    inner join sizes
        on counts.company = sizes.company and counts.size_type = sizes.size_type
    left join {{ ref('measure_exclusions') }} as exclusions
        on counts.company = exclusions.company and counts.measure = exclusions.measure
    where sizes.size_units is not null
)

select
    rates.company,
    rates.measure,
    cast(rates.complaints as bigint) as complaints,
    cast(rates.prior_complaints as bigint) as prior_complaints,
    round(rates.size_units, 3) as size_units,
    round(rates.rate, 2) as complaint_rate,
    round(rates.prior_rate, 2) as prior_complaint_rate,
    round(1e2 * (rates.rate / nullif(rates.prior_rate, 0) - 1), 1) as rate_change_pct,
    rates.has_spike_month,
    case
        when rates.not_ranked_reason is null
            then rank() over (
                partition by rates.measure, rates.not_ranked_reason is null
                order by rates.rate desc
            )
    end as rank_highest_rate,
    rates.not_ranked_reason,
    period.current_start as period_start,
    cast(period.current_end - interval '1' day as date) as period_end
from rates
cross join period
