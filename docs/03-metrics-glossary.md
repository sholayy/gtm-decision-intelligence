# Metrics glossary

One definition per name. Every number the project reports uses exactly one of
these. The three bookings views are different measurements and never stand in
for each other. When the engine, a dbt model, the dashboard, or the README
names a metric, it means the definition here.

## Lead and opportunity counts

- **Lead (reported)**: a row in `leads`. Counts every lead type, including the
  `content_syndication` type that the Q2 reporting-definition change added.
- **Lead (consistent definition)**: a lead whose `lead_type` existed before the
  Q2 definition change, so `content_syndication` is excluded. Use this to
  compare Q1 and Q2 lead volume like for like.
- **Pipeline created (count)**: opportunities with `created_at` in the period.
  What sales opened in the period. Not bookings, not a forecast.
- **Pipeline value created**: `amount` summed over opportunities created in the
  period, open or closed. Opened pipeline, not revenue.

## Win rates

- **Within-segment win rate**: for one segment, matured wins divided by
  consistent-definition leads of that segment created in the period. Holds the
  segment fixed.
- **Blended win rate**: matured wins divided by consistent-definition leads
  across all segments in the period. Moves when the segment mix moves, even when
  every within-segment rate holds flat. Do not read a blended change as a
  conversion change before decomposing the mix.

## Bookings: three distinct views, never interchangeable

- **Calendar bookings**: `booked_amount` summed by the quarter of `booked_at`.
  What finance reports for the quarter. Lags the business by about a sales
  cycle, and understates a quarter when some bookings are recorded late.
- **Cohort bookings (matured)**: for leads created in the period, the `amount`
  of the deals that won within `maturity_days` of the lead. Ties revenue back to
  the lead cohort that produced it, on an equal-maturity basis. The
  forward-looking view.
- **Pipeline value created** (above) is the opened-pipeline view. It is neither
  of the two bookings views.

## Stage metrics (from `opportunity_stage_history`)

- **Stage conversion**: of the opportunities that entered a stage, the share
  that reached the next stage. A funnel, stage to stage.
- **Stage velocity**: median days between entering one stage and entering the
  next.
- **Stage aging**: for an open opportunity, days since it entered its current
  stage.

## The conflation this glossary exists to prevent

"The new pipeline is worth N% less" borrows **cohort bookings** (a matured
revenue measure, tied to the lead cohort) and labels it **pipeline** (the
opportunities opened in the period). They answer different questions. Name the
one you mean.
