-- Time in a stage cannot be negative. Fails the build if ordering or a join
-- error ever produces a negative duration.
select quarter, segment, stage, median_days_in_stage
from {{ ref('fct_velocity') }}
where median_days_in_stage < 0 or p75_days_in_stage < 0 or deals < 0
