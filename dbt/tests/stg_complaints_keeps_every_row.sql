-- The category join must neither drop nor duplicate complaints. Returns a row only on failure.
select raw_rows, clean_rows
from (
    select
        (select count(*) from {{ source('raw', 'complaints') }}) as raw_rows,
        (select count(*) from {{ ref('stg_complaints') }}) as clean_rows
) as counts
where raw_rows <> clean_rows
