-- Months when a company received far more complaints than usual.
--
-- The expected count is the middle value of the previous three months, so one odd month cannot distort it.
-- A jump is at least 1.5 times the expected count and at least 50 complaints above it. Credit reporting is
-- left out: waves of template letters dominate it, and they say little about one company.

with monthly as (
    select company, month_received, product_category, complaints
    from {{ ref('mart_company_monthly') }}
    where product_category <> 'Credit reporting'
),

starts as (
    select company, min(month_received) as first_month
    from monthly
    group by company
),

-- One row for every company, month and product, so a month without complaints counts as zero.
filled as (
    select
        starts.company,
        months.month_received,
        products.product_category,
        coalesce(monthly.complaints, 0) as complaints
    from starts
    cross join (select distinct month_received from monthly) as months
    cross join (select distinct product_category from monthly) as products
    left join monthly
        on starts.company = monthly.company
        and months.month_received = monthly.month_received
        and products.product_category = monthly.product_category
    where months.month_received >= starts.first_month
),

totals as (
    select company, month_received, sum(complaints) as complaints
    from filled
    group by company, month_received
),

previous as (
    select
        company,
        month_received,
        complaints,
        lag(complaints, 1) over (partition by company order by month_received) as back_1,
        lag(complaints, 2) over (partition by company order by month_received) as back_2,
        lag(complaints, 3) over (partition by company order by month_received) as back_3
    from totals
),

expected as (
    select
        company,
        month_received,
        complaints,
        -- The middle of three numbers is their sum without the largest and the smallest.
        back_1 + back_2 + back_3 - greatest(back_1, back_2, back_3) - least(back_1, back_2, back_3)
            as expected_complaints
    from previous
    where back_3 is not null
),

judged as (
    select
        *,
        -- Below 20 a month, small random changes look like large ones.
        expected_complaints >= 20 as is_checked,
        expected_complaints >= 20
        and complaints * 2 >= expected_complaints * 3
        and complaints - expected_complaints >= 50 as is_jump
    from expected
),

product_rises as (
    select
        company,
        month_received,
        product_category,
        complaints * 3 - sum(complaints) over (
            partition by company, product_category
            order by month_received
            rows between 3 preceding and 1 preceding
        ) as rise
    from filled
),

main_products as (
    select
        company,
        month_received,
        product_category,
        row_number() over (
            partition by company, month_received order by rise desc, product_category
        ) as position
    from product_rises
)

select
    judged.company,
    judged.month_received,
    cast(judged.complaints as bigint) as complaints,
    cast(judged.expected_complaints as bigint) as expected_complaints,
    judged.is_checked,
    judged.is_jump,
    case when judged.is_jump then main_products.product_category end as main_product,
    -- Several companies jumping together points to a cause outside any one of them.
    cast(
        sum(case when judged.is_jump then 1 else 0 end) over (partition by judged.month_received)
        as bigint
    ) as companies_jumping
from judged
inner join main_products
    on judged.company = main_products.company
    and judged.month_received = main_products.month_received
    and main_products.position = 1
