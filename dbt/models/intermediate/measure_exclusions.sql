-- Companies whose size figure does not describe the business their complaints are about. They stay in
-- the results with a reason, and without a rank.

select
    company,
    measure,
    exclusion_reason
from (
    values
    (
        'Nelnet',
        'all_per_billion_deposits',
        'Complaints are about student loan servicing; its bank is a small side business'
    ),
    (
        'Ocwen',
        'mortgage_per_1000_loans',
        'Services loans made by others, so loans it originated understate its size'
    )
) as exclusions (company, measure, exclusion_reason)
