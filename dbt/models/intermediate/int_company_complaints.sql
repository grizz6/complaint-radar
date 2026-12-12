-- Complaints per company, month and product, for the companies with an approved match.
-- Response measures count closed complaints only, because open ones have no outcome yet.

select
    members.company,
    complaints.month_received,
    complaints.product_category,
    count(*) as complaints,
    sum(case when complaints.is_response_pending then 0 else 1 end) as closed_complaints,
    sum(
        case when not complaints.is_response_pending and complaints.is_timely then 1 else 0 end
    ) as closed_on_time,
    sum(case when complaints.received_relief then 1 else 0 end) as closed_with_relief
from {{ ref('stg_complaints') }} as complaints
inner join {{ source('raw', 'company_members') }} as members
    on members.member_type = 'cfpb_company' and complaints.company = members.member_id
group by members.company, complaints.month_received, complaints.product_category
