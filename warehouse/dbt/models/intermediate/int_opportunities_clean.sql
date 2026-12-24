-- Opportunities with the data-quality anomalies removed. What the marts read.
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
    is_won
from {{ ref('int_opportunities_flagged') }}
where dq_reason is null
