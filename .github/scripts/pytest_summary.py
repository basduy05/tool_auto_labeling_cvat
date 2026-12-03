"""Write a GitHub Actions job summary from pytest's JUnit report."""

import os
import sys
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path


def summarize(report):
    if not report.is_file():
        return "## Pytest\n\nNo test report was produced. Open the failed step above for details.\n"

    root = ET.parse(report).getroot()
    suites = list(root.iter("testsuite"))
    totals = {
        key: sum(int(suite.get(key, 0)) for suite in suites)
        for key in ("tests", "failures", "errors", "skipped")
    }
    passed = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    lines = [
        "## Pytest",
        "",
        f"**{passed} passed**, {totals['failures']} failed, {totals['errors']} errors, {totals['skipped']} skipped.",
        "Totals include subtests reported by JUnit.",
    ]

    problems = []
    for testcase in root.iter("testcase"):
        problem = testcase.find("failure")
        if problem is None:
            problem = testcase.find("error")
        if problem is not None:
            name = ".".join(filter(None, (testcase.get("classname"), testcase.get("name"))))
            message = " ".join(problem.get("message", "").split())[:300]
            problems.append(f"- <code>{escape(name)}</code> {escape(message)}")

    if problems:
        lines += ["", "### Tests to inspect", "", *problems[:20]]
        if len(problems) > 20:
            lines += ["", f"See the pytest log for {len(problems) - 20} more results."]

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(summarize(Path(sys.argv[1])))
