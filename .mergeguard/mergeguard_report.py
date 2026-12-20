"""MergeGuard pytest plugin for replay jobs (decision D-005).

Load it with `-p mergeguard_report` (this directory must be on PYTHONPATH).
It does nothing unless one of these environment variables is set:

MERGEGUARD_REPORT=<path>
    After the session ends, write one JSON object per test to <path>:
    {"nodeid": ..., "outcome": "passed|failed|error|skipped", "duration_s": ...}
    The outcome combines setup, call and teardown:
    - a failure in the test body is "failed";
    - a failure in setup or teardown is "error";
    - skipped and xfailed tests are "skipped".

MERGEGUARD_ONLY=<path>
    Run only the tests whose node IDs are listed in <path>, one per line.
    Used to rerun exactly the tests that failed on the first attempt.

This file runs inside the environment of the commit under test, so it uses
only hooks that have been stable across many pytest versions, and the
standard library.
"""

import json
import os


class _Recorder:
    def __init__(self, report_path, only_path):
        self.report_path = report_path
        self.only_path = only_path
        self.results = {}  # nodeid -> {"outcome": str, "duration_s": float}

    def pytest_collection_modifyitems(self, session, config, items):
        if not self.only_path:
            return
        with open(self.only_path, encoding="utf-8") as f:
            wanted = {line.rstrip("\n") for line in f if line.strip()}
        keep = [item for item in items if item.nodeid in wanted]
        dropped = [item for item in items if item.nodeid not in wanted]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
        items[:] = keep

    def pytest_runtest_logreport(self, report):
        record = self.results.setdefault(report.nodeid, {"outcome": "passed", "duration_s": 0.0})
        record["duration_s"] += report.duration
        if report.failed:
            if report.when == "call":
                record["outcome"] = "failed"
            elif record["outcome"] != "failed":  # setup/teardown problem
                record["outcome"] = "error"
        elif report.skipped and record["outcome"] == "passed":
            record["outcome"] = "skipped"

    def pytest_sessionfinish(self, session, exitstatus):
        if not self.report_path:
            return
        with open(self.report_path, "w", encoding="utf-8") as f:
            for nodeid, record in self.results.items():
                line = {
                    "nodeid": nodeid,
                    "outcome": record["outcome"],
                    "duration_s": round(float(record["duration_s"]), 6),
                }
                f.write(json.dumps(line, ensure_ascii=False) + "\n")


def pytest_configure(config):
    report_path = os.environ.get("MERGEGUARD_REPORT")
    only_path = os.environ.get("MERGEGUARD_ONLY")
    if report_path or only_path:
        config.pluginmanager.register(_Recorder(report_path, only_path), "mergeguard-recorder")
