-- One row per active FDIC-insured bank. The FDIC reports thousands of dollars; these are dollars.

select
    cert as fdic_cert,
    name as bank_name,
    stname as state_name,
    -- Independent banks have a blank holding company, so they stand as their own group.
    coalesce(nullif(trim(rssdhcr), ''), concat('cert-', cast(cert as varchar))) as bank_group_id,
    coalesce(nullif(trim(namehcr), ''), name) as bank_group_name,
    asset * 1000 as assets_usd,
    dep * 1000 as deposits_usd,
    repdte as report_date
from {{ source('raw', 'fdic_institutions') }}
