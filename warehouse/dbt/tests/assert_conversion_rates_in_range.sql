-- Conversion rates are proportions: between 0 and 1. A rate above 1 would mean
-- the join to opportunities multiplied rows, so this fails the build if it does.
select quarter, segment, lead_to_opp_rate, win_rate
from {{ ref('fct_conversion') }}
where lead_to_opp_rate > 1 or lead_to_opp_rate < 0
   or win_rate > 1 or win_rate < 0
