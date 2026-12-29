from __future__ import annotations

SKIPS = frozenset(
    {
        "pytest.skip",
        "pytest.importorskip",
        "pytest.mark.skip",
        "pytest.mark.skipif",
        "unittest.skip",
        "unittest.skipIf",
        "unittest.skipUnless",
        "unittest.SkipTest",
    }
)
XFAILS = frozenset({"pytest.xfail", "pytest.mark.xfail", "unittest.expectedFailure"})
