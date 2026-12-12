-- One row per marketing lead, typed from raw text.
select
    lead_id,
    account_id,
    created_at::timestamp      as created_at,
    segment,
    channel,
    lead_type
from {{ source('raw', 'leads') }}
