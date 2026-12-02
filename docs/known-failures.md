# Known failures to fix in a separate commit

These came with the fork: an unchanged checkout of upstream commit 009b5d2
gives the same results. Delete this note once they are fixed.

- **Test:** `tests/test_webkit_transport.py::test_repo_groups_in_narrow_webkit_panel`
  fails with "narrow panel does not overflow" (the WebKit check of repository
  groups in a narrow panel).
- **Lint (`ruff check`):** 27 findings, 26 lines over 100 characters (E501) and
  one ambiguous character (RUF001), in `src/agentsidebar/ui.py` (13),
  `tests/test_webkit_transport.py` (10) and `tests/test_ui.py` (4).
- **Formatting (`ruff format --check`):** 7 files would be reformatted.
- **Types (`mypy src`):** 4 errors in `src/agentsidebar/server.py` around
  line 1204: a `SessionRow | None` is used without checking for `None`.
