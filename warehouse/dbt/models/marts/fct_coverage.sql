-- Coverage: open pipeline as of a vantage date, by segment. A forward read, so
-- it is taken from a point in time (coverage_as_of) when deals are still open,
-- not from the end of the data when everything has closed. Unweighted: the face
-- value of open pipeline, no win probability yet. The target it is measured
-- against is the customer's quota, which is not in this data, so the ratio is
-- computed in the engine with that caveat; this model reports the pipeline.
with as_of as (
    select cast('{{ var("coverage_as_of", "2026-07-01") }}' as date) as d
),
open_pipeline as (
    select o.segment, o.amount
    from {{ ref('int_opportunities_clean') }} o, as_of
    where o.created_at <= as_of.d
      and (o.closed_at is null or o.closed_at > as_of.d)
)
select
    (select d from as_of)   as as_of_date,
    segment,
    count(*)                as open_opps,
    sum(amount)             as open_pipeline_value
from open_pipeline
group by segment
order by segment
