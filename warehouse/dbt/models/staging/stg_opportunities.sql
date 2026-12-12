-- One row per opportunity, typed from raw text. closed_at is null while open.
select
    opportunity_id,
    lead_id,
    account_id,
    segment,
    channel,
    owner_id,
    created_at::timestamp              as created_at,
    stage,
    amount::numeric(14,2)              as amount,
    nullif(closed_at, '')::timestamp   as closed_at,
    is_won::boolean                    as is_won
from {{ source('raw', 'opportunities') }}
