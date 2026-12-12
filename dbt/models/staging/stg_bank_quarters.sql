-- One row per bank and quarter, in dollars.

select
    cert as fdic_cert,
    repdte as quarter_end,
    asset * 1000 as assets_usd,
    dep * 1000 as deposits_usd
from {{ source('raw', 'fdic_financials') }}
