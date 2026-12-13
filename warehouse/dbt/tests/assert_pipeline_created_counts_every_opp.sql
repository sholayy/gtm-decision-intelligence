-- Every opportunity is counted exactly once. The mart's total opps_created must
-- equal the staged opportunities table; if the join to leads dropped or
-- duplicated a row, these diverge and the build fails.
with mart as (
    select coalesce(sum(opps_created), 0) as n from {{ ref('fct_pipeline_created') }}
),
source_rows as (
    select count(*) as n from {{ ref('stg_opportunities') }}
)
select mart.n as mart_total, source_rows.n as source_total
from mart, source_rows
where mart.n <> source_rows.n
