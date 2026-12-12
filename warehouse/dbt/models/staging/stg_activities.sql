-- One row per sales touch, typed from raw text.
select
    activity_id,
    opportunity_id,
    owner_id,
    activity_at::timestamp     as activity_at,
    activity_type,
    note
from {{ source('raw', 'activities') }}
