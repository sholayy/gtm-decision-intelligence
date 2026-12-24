-- Velocity and stage-aging: how long deals sit in each stage, by cohort quarter
-- and segment. Time in a stage is the gap from entering it to entering the next
-- one, read from the stage-history timeline per opportunity. The terminal stage
-- (Closed Won/Lost) has no exit, so it carries no duration and is dropped. This
-- is a retrospective read: it needs no target and no vantage date. Comparing a
-- segment's stage times quarter over quarter shows whether deals are slowing
-- (an execution signal) or moving at the same pace (consistent with a mix story).
-- Grain: one row per cohort quarter per segment per stage.
with events as (
    select
        opportunity_id,
        stage,
        entered_at,
        lead(entered_at) over (partition by opportunity_id order by entered_at) as next_entered_at
    from {{ ref('stg_opportunity_stage_history') }}
),
durations as (
    select
        o.segment,
        date_trunc('quarter', o.created_at)::date as quarter,
        e.stage,
        (e.next_entered_at::date - e.entered_at::date)     as days_in_stage
    from events e
    join {{ ref('int_opportunities_clean') }} o on o.opportunity_id = e.opportunity_id
    where e.next_entered_at is not null   -- drop the terminal stage, which has no exit
)
select
    quarter,
    segment,
    stage,
    count(*)                                                                as deals,
    round(percentile_cont(0.5)  within group (order by days_in_stage))      as median_days_in_stage,
    round(percentile_cont(0.75) within group (order by days_in_stage))      as p75_days_in_stage
from durations
group by quarter, segment, stage
order by quarter, segment, stage
