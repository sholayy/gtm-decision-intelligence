-- Pipeline created: qualified opportunities opened in the period, by segment,
-- as count and value. `reported` counts every opportunity; `_consistent` drops
-- the ones that came from the Q2 reporting-definition lead type, so the artifact
-- cannot read as growth. Grain: one row per quarter per segment.
with opp as (
    select
        o.opportunity_id,
        o.segment,
        o.created_at,
        o.amount,
        l.lead_type
    from {{ ref('int_opportunities_clean') }} o
    join {{ ref('int_leads_clean') }} l on o.lead_id = l.lead_id
)
select
    date_trunc('quarter', created_at)::date                                            as quarter,
    segment,
    count(*)                                                                           as opps_created,
    count(*) filter (where lead_type <> '{{ var("definition_change_lead_type") }}')    as opps_created_consistent,
    sum(amount)                                                                        as pipeline_value_created,
    sum(amount) filter (where lead_type <> '{{ var("definition_change_lead_type") }}') as pipeline_value_created_consistent
from opp
group by 1, 2
order by 1, 2
