-- Within-segment conversion: the metric that separates mix from execution.
-- For each lead cohort (quarter of lead creation, consistent definition) and
-- segment: how many leads became opportunities, and the matured win rate, where
-- a lead counts as won only if its deal closed within its segment's maturity
-- window of the lead. Each segment has its own window, set to about its observed
-- 90th-percentile lead-to-close time (see dbt_project.yml), so a fast segment is
-- judged fast instead of waiting on a slow one's clock. Comparing a segment
-- quarter over quarter on a fixed window is what makes a win-rate change real
-- rather than a timing artifact. Grain: one row per quarter per segment.
with cohort as (
    select
        lead_id,
        segment,
        created_at,
        date_trunc('quarter', created_at)::date as quarter
    from {{ ref('int_leads_clean') }}
    where lead_type <> '{{ var("definition_change_lead_type") }}'
),
joined as (
    select
        c.quarter,
        c.segment,
        c.lead_id,
        o.opportunity_id,
        (o.is_won
         and o.closed_at is not null
         and o.closed_at <= c.created_at + make_interval(days =>
               case c.segment
                 when 'Enterprise' then {{ var("maturity_days_enterprise", 120) }}
                 when 'Mid-Market' then {{ var("maturity_days_mid_market", 75) }}
                 when 'SMB'        then {{ var("maturity_days_smb", 35) }}
                 else {{ var("maturity_days_default", 120) }}
               end)) as matured_win
    from cohort c
    left join {{ ref('int_opportunities_clean') }} o on o.lead_id = c.lead_id
)
select
    quarter,
    segment,
    count(distinct lead_id)                                                                 as leads_consistent,
    count(distinct opportunity_id)                                                          as opps_created,
    round(count(distinct opportunity_id)::numeric / nullif(count(distinct lead_id), 0), 4)  as lead_to_opp_rate,
    count(*) filter (where matured_win)                                                     as matured_wins,
    round((count(*) filter (where matured_win))::numeric / nullif(count(distinct lead_id), 0), 4) as win_rate
from joined
group by 1, 2
order by 1, 2
