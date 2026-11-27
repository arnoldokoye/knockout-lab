# Labeling guide

Read the title and each qualifications heading. Explicit wording overrides
a heading. Minimum qualifications establish requirements. Preferred
qualifications establish preferences. When both appear, encode the
mandatory threshold and quote its evidence. Use null strength for factual
information such as a scheduled internship term. Ignore EEO boilerplate.
When unsure, select **unclear**, attach the relevant quote, and add a note.
Mark the posting unusable if it merges different jobs and you cannot tell
which requirements belong to the advertised role.

## Headings and strength (applies to every field)

- Required headings: "Requirements", "Qualifications" (plain), "Minimum" or
  "Basic Qualifications", "What you'll bring", "You have", "We're looking for".
- Preferred headings: "Preferred", "Desired", "Nice to have", "Bonus",
  "Ideal candidate", "We're excited if you have".
- The heading decides strength unless the line itself says must or required.
  "Minimum 3.0 GPA" under a Desired heading → preferred.
- A line outside any qualifications list, with no must or required wording,
  gets null strength.
- Use the **Mark unusable** button for a merged posting whose requirements you
  cannot assign to the advertised role.

## Degree

Record the minimum level, whether the candidate needs to pursue or already
hold it, and only explicitly eligible majors. Treat an explicit equivalent
experience route as removing a strict degree minimum. Use `none` when the
posting explicitly permits that route. A degree in a student-track title
can establish enrollment eligibility. Returning to school establishes
student status, so use unclear for degree when no level is supplied.
"Undergraduate" means bachelor unless the posting names an associate
degree, so "undergraduate or graduate degree" → bachelor.

- **No level named** ("pursuing a degree in computer science") → unclear,
  quote the line, and note the majors.
- **Kind.** For an intern or co-op posting, a degree line means enrolled_in
  unless it says completed or earned. "Pursuing or completed" → either. A
  new-grad or full-time posting → earned.
- **Fields.** List only majors named in the degree requirement itself. Leave
  out catch-alls ("or related field", "STEM disciplines"). Leave out majors given
  only as examples ("e.g.", "such as") or only under a preferred heading.
- **High school diploma floor** → none, either, no fields.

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
- A GPA line with no preferred wording and no preferred heading → required,
  even in a plain list with no heading (“A cumulative 3.0 GPA.” → 3.0, required).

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
- Enrollment *during* the internship ("must remain enrolled throughout the
  internship", "enrolled full time in Fall 2027") → not_stated. Every student
  meets it; the degree field records enrollment. Only a rule to return to school
  *after* the internship stays unclear.
- A year only ("Class of 2028", "graduating in 2028") → earliest 2028-01,
  latest 2028-12. A range of years spans all of them.
- A season only ("graduating Fall 2027") → unclear with the quote. Seasons do
  not map to exact months.
- **Class standing** ("rising seniors", "junior or senior standing",
  "sophomore or higher") → unclear, quote the line, and write the standing
  in the note, for example "class standing: rising senior". It is a real
  knockout, so keep the evidence.

## Sponsorship

Track whether employer immigration sponsorship is available for the role.
A generic authorization requirement alone does not specify sponsorship.

- “We do not sponsor now or in the future. You must be authorized to work without sponsorship.”
  → not_available, required.
- “Visa sponsorship is available for this position.” → available, null strength.
- “Sponsorship is not offered for this role.” (outside any requirements list)
  → not_available, null strength. The same line under a Requirements or
  Minimum Qualifications heading, or with "must"/"required", → required.
- “We will not consider candidates who require sponsorship.” → not_available,
  required.
- Permanent, unrestricted, or indefinite work authorization required →
  not_available, required. It excludes anyone who needs a visa.
- CPT/OPT-only statements, J-1-only, or transfer-only sponsorship → unclear
  with a note.

Quotes must contain the evidence itself (the GPA number, the dates, the
sponsorship sentence). A heading such as "Position Requirements" is never a
quote on its own.

## Citizenship or clearance

Use the citizen flag for explicit U.S. citizenship only. Record U.S. person,
residency, or similar eligibility language under `other`. Distinguish an
active clearance requirement from the ability to obtain one.

`other` holds legal-status, residency, and identity-based eligibility limits:
U.S. person, permanent resident, a state or years-in-U.S. residency rule,
another country's citizenship, a program open only to one group. Plain work
authorization never goes here (that is sponsorship or nothing). Neither does a
driver's license or an age rule, a work-location rule ("must be physically
located in the U.S."), or an event-attendance rule. Keep `other` short; the wording does not need
to match anyone else's.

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

- Record weeks only when the posting states weeks or months. A range ("10-12
  weeks") or a span of dates → null weeks, with the range in the note.
- Name the season from months when every month falls in one season
  (June–August → summer).
- A January–May co-op or internship → spring.
- "Must be available June through August" → required. A plain term fact →
  null strength.

- “Spring 2027 co-op. This assignment is intended to be 6 months in duration.”
  → spring, 2027, null start unless stated, 26 weeks, null strength.

- “This is a 10-week Summer 2027 internship beginning in June 2027.”
  → summer, 2027, 2027-06, 10 weeks, null strength.
- “Year-round Co-op. Minimum 12 weeks. Summer Lab Intern. Minimum 8 weeks.”
  → mark unusable if both postings are merged and the advertised role is
  unclear. If the co-op is unambiguously the advertised role, record
  year_round, null year and start, 12 weeks, required.
