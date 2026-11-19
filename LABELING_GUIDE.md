# Labeling guide

Read the title and each qualifications heading. Explicit wording overrides
a heading. Minimum qualifications establish requirements. Preferred
qualifications establish preferences. When both appear, encode the
mandatory threshold and quote its evidence. Use null strength for factual
information such as a scheduled internship term. Ignore EEO boilerplate.
When unsure, select **unclear**, attach the relevant quote, and add a note.
Mark the posting unusable if it merges different jobs and you cannot tell
which requirements belong to the advertised role.

## Degree

Record the minimum level, whether the candidate needs to pursue or already
hold it, and only explicitly eligible majors. Treat an explicit equivalent
experience route as removing a strict degree minimum. Use `none` when the
posting explicitly permits that route. A degree in a student-track title
can establish enrollment eligibility. Returning to school establishes
student status, so use unclear for degree when no level is supplied.
"Undergraduate" means bachelor unless the posting names an associate
degree, so "undergraduate or graduate degree" → bachelor.

- “Actively enrolled in an accredited undergraduate or graduate degree
  program.” → bachelor, enrolled_in, no fields, required.

- “Required Qualifications. Currently pursuing a BS/MS in statistics.”
  → bachelor, enrolled_in, statistics, required.
- Title “PhD Intern.” Body “Preferred Qualifications. Master's degree in
  economics or equivalent experience.” → PhD, enrolled_in, required from
  the title. The body preference does not establish a separate degree floor.

## GPA

Record a numeric floor on a 4.0 scale. A conventional GPA up to 4 with no
scale given may be treated as 4.0. Mark another stated scale unclear and
record it in the note.

- “Minimum cumulative GPA of 3.0/4.0.” → 3.0, required.
- “Preferred GPA of 8.5 out of 10.” → unclear, preferred, with a note on the scale.

## Graduation window

Record only supported month bounds. A requirement to return to school after
the internship is insufficient to identify a graduation month. Treat strict
before/after wording as excluding the named month only if the language
clearly excludes the whole month. Mark unclear if the constraint cannot be
mapped to inclusive month bounds.

- “Candidates must be graduating between Dec 2026 and Jun 2027.”
  → earliest 2026-12, latest 2027-06, required.
- “Must be returning to school after the internship.”
  → unclear, required, with a note about the missing graduation bounds.

## Sponsorship

Track whether employer immigration sponsorship is available for the role.
A generic authorization requirement alone does not specify sponsorship.

- “We do not sponsor now or in the future. You must be authorized to work without sponsorship.”
  → not_available, required.
- “Visa sponsorship is available for this position.” → available, null strength.
- “Sponsorship is not offered for this role.” (outside any requirements list)
  → not_available, null strength. The same line under a Requirements or
  Minimum Qualifications heading, or with "must"/"required", → required.

Quotes must contain the evidence itself (the GPA number, the dates, the
sponsorship sentence). A heading such as "Position Requirements" is never a
quote on its own.

## Citizenship or clearance

Use the citizen flag for explicit U.S. citizenship only. Record U.S. person,
residency, or similar eligibility language under `other`. Distinguish an
active clearance requirement from the ability to obtain one.

- “Candidates must be US persons (ITAR).” → citizen false, clearance null,
  other “US persons (ITAR)”, required.
- “You must be eligible to obtain a Secret clearance. We are an equal
  opportunity employer regardless of national origin.” → citizen false,
  clearance obtainable, other “Secret”, required. Quote the first sentence only.

## Term

Record the role's scheduled season, year, start month, or duration in weeks.
Leave unsupported components null. Application and graduation dates are
separate from the employment term. Convert months to weeks at 4.33 weeks per
month, rounded (3 months → 13, 6 months → 26), and quote the duration text.

- “Spring 2027 co-op. This assignment is intended to be 6 months in duration.”
  → spring, 2027, null start unless stated, 26 weeks, null strength.

- “This is a 10-week Summer 2027 internship beginning in June 2027.”
  → summer, 2027, 2027-06, 10 weeks, null strength.
- “Year-round Co-op. Minimum 12 weeks. Summer Lab Intern. Minimum 8 weeks.”
  → mark unusable if both postings are merged and the advertised role is
  unclear. If the co-op is unambiguously the advertised role, record
  year_round, null year and start, 12 weeks, required.
