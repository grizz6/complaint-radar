select lei, activity_year
from {{ ref('stg_mortgage_lenders') }}
group by lei, activity_year
having count(*) > 1
