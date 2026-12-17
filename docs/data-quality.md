# Data Quality

Quality is computed from stored observations and registry metadata. It is not stored in SQLite and does not change or remove source values. All tests use synthetic observations.

## Statuses

| Status | Meaning |
|---|---|
| `MISSING` | No finite, non-NULL observations are available. Missing is not zero. |
| `SUSPECT` | A unit mismatch, unusually large relative move, scale change, or robust outlier rule needs review. |
| `REVISED` | At least one stored value or publication status for the series was revised. |
| `GAPS` | The observation dates exceed the configured cadence and calendar tolerance. |
| `STALE` | The latest observation is older than its frequency threshold. |
| `OK` | None of the configured checks raised a flag. This is not a guarantee of source accuracy. |

When multiple checks apply, the displayed status is selected in this order: `SUSPECT`, `REVISED`, `GAPS`, `STALE`, `OK`. All detected reasons remain visible. `MISSING` applies when there is no finite published value.

## Cadence and staleness

The existing indicator thresholds are reused: daily 5 days, weekly 12, fortnightly 21, monthly 46 and quarterly 137 days. A future observation date is not stale.

Gap checks use the series frequency:

- BTC/USD expects every calendar day.
- Other daily series count weekdays only and tolerate up to two missing weekday sessions. This avoids treating common source holidays as errors without pretending an exchange-specific holiday calendar is available.
- Weekly and fortnightly gaps are flagged when adjacent observations are more than 14 and 28 days apart, respectively.
- Monthly and quarterly series are checked for missing calendar months or quarters between observations.

The weekday tolerance can hide one or two genuinely missing sessions. The dashboard reports that calendar-specific holidays are not modeled; a verified source calendar can replace this conservative rule later.

## Suspect values and revisions

Thresholds live together in `db/quality.py`:

- A non-`FLOW` move greater than 50% from the previous observation is flagged for review.
- A change in absolute scale of at least 100x is flagged for any metric type.
- With at least eight earlier changes, the latest absolute change is compared with the historical median and median absolute deviation (MAD); a deviation above eight scaled MADs is flagged.
- Stored units are compared with the series unit in SQLite. Revisions come from `observation_revision`, which is populated by the database trigger when value or publication status changes.

These are conservative screening heuristics, not market validation. Real large moves can be valid. A flag never overwrites the source value; inspect the source and recorded reason before drawing a conclusion.