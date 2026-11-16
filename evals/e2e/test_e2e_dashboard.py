"""Handoff §7 step 5: the dashboard served on port 0 and fetched over HTTP (KAN-23/114/112/113).

TODO(KAN-143): web/dashboard is being changed in PR #71, so its end-to-end flows land after that merges:
start `python -m web.dashboard --port 0` on an e2e store, then fetch /, /session/<rel> and /ask?q=nginx
with a no-proxy opener and check the session and its incident appear. (evals.demo step E8 already smokes
the dashboard on the mock sessions; see test_e2e_demo.py.)"""

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.skip(reason="dashboard e2e lands with KAN-143 after #71")]


def test_dashboard_serves_the_store_over_http():
    raise AssertionError("not written yet: see the module docstring")
