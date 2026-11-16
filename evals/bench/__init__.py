"""evals/bench - the autodocs benchmark harness (epic KAN-11).

Modules land here ticket by ticket:

* ``rules``   - pass-rule loading, freezing and evaluation (KAN-64, this ticket).
* ``compare`` - candidate comparison on the dev split (KAN-64, this ticket).
* ``metrics`` / ``runner`` - metrics and the directory runner (KAN-62).
* ``candidate`` - a runner report as a candidate metrics file, so harness runs
  go through the pass rules (KAN-141).

One package, imported as ``evals.bench`` from the repo root (KAN-141: the KAN-64
half used to be imported as ``bench`` from inside ``evals/``).
"""
