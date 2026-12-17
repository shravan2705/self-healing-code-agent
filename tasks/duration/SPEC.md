# parse_duration(text) -> int

Convert a human duration like `"1h30m"` into whole seconds.

- Units: `d` (days), `h` (hours), `m` (minutes), `s` (seconds). Case-insensitive.
- Parts can be combined (`"1d2h"`) and separated by spaces (`"1h 15m"`).
- Numbers may have decimals (`"1.5h"` is 5400). Round the total to the nearest second.
- Anything else (empty string, unknown unit, stray text such as `"10 minutes"`) raises `ValueError`.
