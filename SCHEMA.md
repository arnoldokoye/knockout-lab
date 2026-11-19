# Knockout label schema

Each record has a `labels` object with exactly six keys. Each key contains
`{"status":"not_stated","value":null,"strength":null,"quotes":[]}` by default.

| Status | Value | Strength | Quotes |
| --- | --- | --- | --- |
| `stated` | Typed value below | `required`, `preferred`, or null | One or more |
| `not_stated` | null (`"not_stated"` also accepted for sponsorship) | null | Empty |
| `unclear` | null | `required`, `preferred`, or null | Any available evidence |

Use null strength for a stated fact without mandatory or preferred wording.
Use `unclear` with a posting note when the evidence supports incompatible
interpretations or the schema cannot express the requirement. Quotes are
case-sensitive, nonempty substrings of the posting description or title, with
runs of whitespace collapsed and ends trimmed. A quote cannot span the two.

| Field | Stated value |
| --- | --- |
| `degree` | `{"min_level":"none\|associate\|bachelor\|master\|phd","kind":"enrolled_in\|earned\|either","fields":[]}`. Use a list of explicitly stated majors, or an empty list. |
| `gpa_minimum` | A number from 0 through 4 on the 4.0 scale. Other scales are unclear. |
| `graduation_window` | `{"earliest":"YYYY-MM","latest":"YYYY-MM"}`. Bounds are inclusive. Either may be null. |
| `sponsorship` | `"not_available"` or `"available"`. Absence is represented by status `not_stated`. |
| `citizenship_or_clearance` | `{"us_citizen_required":false,"clearance":null,"other":null}`. Clearance is `"none"`, `"required"`, `"obtainable"`, or null. Use `other` for extra eligibility terms. |
| `term` | `{"season":null,"year":null,"start":null,"duration_weeks":null}`. Season is `spring\|summer\|fall\|winter\|year_round`, year is an integer, start is `YYYY-MM`, and duration is a positive integer. At least one component is populated. |

Each component of a stated object is present, including nullable keys. Month
strings have four-digit years and two-digit months. Blank strings and empty
quotes do not represent evidence.
