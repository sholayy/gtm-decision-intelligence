-- Open pipeline cannot be negative. Fails the build if a sign or join error
-- ever produces a negative count or value.
select segment, open_opps, open_pipeline_value
from {{ ref('fct_coverage') }}
where open_opps < 0 or open_pipeline_value < 0
