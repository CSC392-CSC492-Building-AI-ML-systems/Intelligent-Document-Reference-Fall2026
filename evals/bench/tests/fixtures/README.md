# Fixtures for the KAN-64 pass-rule tests

**Everything in this folder is hand-written. None of it is model output, and none
of it is a measurement of anything.** The numbers were chosen to exercise the
comparison logic (one candidate comfortably above the floor, one below it, one
missing a metric family, one that duplicates another's prediction hash), not to
describe how any model performs.

Every candidate file carries `"fixture": true`, and `compare.py` emits a warning
for any candidate with that flag, so a fixture cannot quietly end up in a
published comparison.

The fixture margins used by the gating tests are set **in the test code**
(`test_rules.py::complete_rules`), not in a committed rules file, so that no
committed file in this repository contains a numeric pass threshold until the
team agrees one. The real `evals/rules.json` has every threshold slot unset.
