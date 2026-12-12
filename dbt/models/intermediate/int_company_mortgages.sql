-- Home loans originated per company and year, adding up every lender it owns.

select
    members.company,
    lenders.activity_year,
    sum(lenders.originations) as originations
from {{ ref('stg_mortgage_lenders') }} as lenders
inner join {{ source('raw', 'company_members') }} as members
    on members.member_type = 'hmda_lei' and lenders.lei = members.member_id
group by members.company, lenders.activity_year
