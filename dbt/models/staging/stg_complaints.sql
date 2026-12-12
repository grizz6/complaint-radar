-- One row per complaint, with consistent product categories across all years.

with complaints as (
    select * from {{ source('raw', 'complaints') }}
),

categories as (
    select * from {{ ref('product_categories') }}
)

select
    c.complaint_id,
    c.date_received,
    cast(date_trunc('month', c.date_received) as date) as month_received,
    coalesce(specific.product_category, general.product_category) as product_category,
    c.product as original_product,
    c.sub_product as original_sub_product,
    c.issue,
    c.sub_issue,
    c.company,
    -- The CFPB spells this one out instead of using its postal code.
    case
        when c.state = 'UNITED STATES MINOR OUTLYING ISLANDS' then 'UM'
        else c.state
    end as state_code,
    c.zip_code,
    c.submitted_via,
    c.company_response_to_consumer as company_response,
    c.company_response_to_consumer = 'In progress' as is_response_pending,
    c.company_response_to_consumer in (
        'Closed with monetary relief', 'Closed with non-monetary relief', 'Closed with relief'
    ) as received_relief,
    c.timely_response = 'Yes' as is_timely,
    -- Partition columns, kept so that queries can skip months they do not need.
    c.year,
    c.month
from complaints as c
left join categories as specific
    on c.product = specific.product and c.sub_product = specific.sub_product
left join categories as general
    on c.product = general.product and general.sub_product = '*'
