-- One row per mortgage lender and year. Applications exclude loans bought from other lenders.

select
    lei,
    name as lender_name,
    year as activity_year,
    applications,
    originations,
    originated_amount as originated_usd
from {{ source('raw', 'hmda_lender_volumes') }}
