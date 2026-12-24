-- Data-quality pass over opportunities.
-- Flags an impossible timeline: a close date earlier than the create date, which
-- only a bad integration write produces. dq_reason is null for clean rows.
select
    opportunity_id,
    lead_id,
    account_id,
    segment,
    channel,
    owner_id,
    created_at,
    stage,
    amount,
    closed_at,
    is_won,
    case
        when closed_at is not null and closed_at < created_at
        then 'out_of_order_timestamp'
    end as dq_reason
from {{ ref('stg_opportunities') }}
