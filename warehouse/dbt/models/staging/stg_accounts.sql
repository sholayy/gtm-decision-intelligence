-- One row per account, typed from raw text. No business logic.
select
    account_id,
    segment,
    industry,
    region,
    employee_count::int        as employee_count,
    created_at::timestamp      as created_at
from {{ source('raw', 'accounts') }}
