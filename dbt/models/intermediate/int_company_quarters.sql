-- Total assets and deposits per company and quarter, adding up every bank it owns.

select
    members.company,
    quarters.quarter_end,
    sum(quarters.assets_usd) as assets_usd,
    sum(quarters.deposits_usd) as deposits_usd
from {{ ref('stg_bank_quarters') }} as quarters
inner join {{ source('raw', 'company_members') }} as members
    on members.member_type = 'fdic_cert'
    and cast(quarters.fdic_cert as varchar) = members.member_id
group by members.company, quarters.quarter_end
