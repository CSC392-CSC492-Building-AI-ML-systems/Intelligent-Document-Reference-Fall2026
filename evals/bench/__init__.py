"""evals/bench - the autodocs benchmark harness (epic KAN-11).

Modules land here ticket by ticket:

* ``rules``   - pass-rule loading, freezing and evaluation (KAN-64, this ticket).
* ``compare`` - candidate comparison on the dev split (KAN-64, this ticket).
* ``metrics`` / ``runner`` / ``adapters`` - metrics and the directory runner (KAN-61).

Nothing in this package imports the others at module level, so the KAN-64 half
works before KAN-61 lands.
"""
