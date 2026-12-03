# Participant age ranges

Validator 0.7.1 extends the required `participant_age` CSV field in schema 3.2.0 to
preserve the granularity released by a study:

| Value | Meaning |
| --- | --- |
| `35` | Exact integer age of 35 years |
| `26-30` | Inclusive integer range: ages 26 through 30 |
| `65-inf` | Inclusive lower bound: age 65 or older; upper bound unspecified |

Spaces around the ASCII hyphen are accepted, including `56- 60`. Use lowercase
`inf` only as the upper endpoint. Finite ages and endpoints must be integers
between 0 and 120. A finite lower endpoint must not exceed the upper endpoint;
`35-35` is allowed. `65-inf` does not mean an exact age of 65, and it does not
assign an infinite age to a participant. No midpoint or representative age is
generated. Missing ages remain errors.

The Table Schema uses `string` to represent mixed exact ages and ranges in CSV.
Its required/pattern constraints check presence and lexical form. The validator
also checks numerical bounds and endpoint ordering. Canonical 3.1.0 and older
bundles retain the integer-only requirement.

Use validator 0.7.1 or later to verify a 3.2.0 package containing age ranges.
