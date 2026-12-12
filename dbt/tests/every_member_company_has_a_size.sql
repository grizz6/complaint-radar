-- Every matched company needs at least one size figure, or it would silently vanish from the rankings.
select distinct members.company
from {{ source('raw', 'company_members') }} as members
left join {{ ref('int_company_quarters') }} as quarters on members.company = quarters.company
left join {{ ref('int_company_mortgages') }} as mortgages on members.company = mortgages.company
where
    quarters.company is null
    and mortgages.company is null
    {% if env_var('DBT_DATA', 'full') == 'samples' %} and false {% endif %}
