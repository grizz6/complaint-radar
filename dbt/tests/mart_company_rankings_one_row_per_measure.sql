select company, measure
from {{ ref('mart_company_rankings') }}
group by company, measure
having count(*) > 1
