-- One row per stage an opportunity entered, with the date it entered.
select
    stage_event_id,
    opportunity_id,
    stage,
    entered_at::timestamp      as entered_at
from {{ source('raw', 'opportunity_stage_history') }}
