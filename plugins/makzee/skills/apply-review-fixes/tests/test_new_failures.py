"""Tests for scripts/new_failures.py.

    python3 -m unittest discover -s plugins/makzee/skills/apply-review-fixes/tests

Fixtures are real output from cargo 1.98, ruff 0.16, mypy 2.3, ESLint 9 (via
`npm run lint`), tsc 5.9 and dart analyze, captured the way SKILL.md captures
it (`<cmd> > file 2>&1; echo "exit=$?" >> file`), colour codes included.
`<name>.txt` is a run's output and `<name>.src/` the source tree it ran on;
`*_baseline` / `*_two_errors` runs are the pre-fix side of a pair.
"""
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "new_failures.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
ESLINT_ROOT = "/home/dev/app"  # ESLint prints absolute paths; the captured project root

_spec = importlib.util.spec_from_file_location("new_failures", SCRIPT)
nf = importlib.util.module_from_spec(_spec)
sys.modules["new_failures"] = nf
_spec.loader.exec_module(nf)


class TreeSources:
    """Sources read from two fixture trees instead of HEAD and the working tree."""

    def __init__(self, base: dict, cur: dict):
        self.base, self.cur = base, cur

    @staticmethod
    def from_fixtures(baseline: str, current: str) -> "TreeSources":
        def load(name):
            root = FIXTURES / f"{name}.src"
            return {p.relative_to(root).as_posix(): p.read_text().splitlines() for p in root.rglob("*") if p.is_file()}
        return TreeSources(load(baseline), load(current))

    @staticmethod
    def _key(path):
        return path[len(ESLINT_ROOT) + 1:] if path.startswith(ESLINT_ROOT + "/") else path.removeprefix("./")

    def baseline(self, path):
        return self.base.get(self._key(path))

    def current(self, path):
        return self.cur.get(self._key(path))


class NoSources:
    def baseline(self, path):
        return None

    def current(self, path):
        return None


def run(name: str):
    return nf.parse((FIXTURES / f"{name}.txt").read_text())


def new(baseline: str, current: str) -> list:
    return nf.new_failures(run(baseline), run(current), TreeSources.from_fixtures(baseline, current))


def new_text(baseline: str, current: str, base_src=None, cur_src=None) -> list:
    sources = TreeSources(base_src, cur_src) if base_src is not None else NoSources()
    return nf.new_failures(nf.parse(baseline), nf.parse(current), sources)


class CargoSummaries(unittest.TestCase):
    def test_could_not_compile_count_change_is_not_a_failure(self):
        # "due to 2 previous errors" -> "due to 1 previous error": the fix removed an error.
        self.assertEqual(new("cargo_two_errors", "cargo_one_error_removed"), [])

    def test_generated_warnings_summary_change_is_not_a_failure(self):
        # "warning: `foo` (bin "foo") generated 2 warnings" -> "... generated 1 warning"
        self.assertEqual(new("cargo_warn_baseline", "cargo_warn_removed_one"), [])

    def test_summary_lines_are_status_not_diagnostics(self):
        r = run("cargo_two_errors")
        self.assertIn('error: could not compile `foo` (bin "foo") due to 2 previous errors', r.unlocated)
        self.assertEqual(len(r.diagnostics), 2)
        w = run("cargo_warn_baseline")
        self.assertTrue(any(u.startswith('warning: `foo` (bin "foo") generated 2 warnings') for u in w.unlocated))
        self.assertEqual(len(w.diagnostics), 2)


class OtherSummaries(unittest.TestCase):
    def test_tsc_pretty_summary_and_file_table_are_status(self):
        r = run("tsc_pretty_new")
        self.assertEqual([d.where for d in r.diagnostics], ["src/a.ts:3:7", "src/b.ts:2:14"])
        self.assertIn("Found 2 errors in 2 files.", r.unlocated)
        self.assertIn("1 src/b.ts:2", r.unlocated)  # `Errors  Files` table row
        self.assertIn("Found 2 errors in the same file, starting at: src/a.ts:1", run("tsc_pretty_baseline").unlocated)

    def test_found_n_lines_are_status(self):
        self.assertIn("Found 2 errors.", run("ruff_baseline").unlocated)
        self.assertIn("Found 1 error in 1 file (checked 1 source file)", run("mypy_baseline").unlocated)

    def test_tsc_pretty_removed_error_is_not_a_failure(self):
        # summary goes from "Found 2 errors in the same file, starting at: src/a.ts:1" to "starting at: src/a.ts:3"
        self.assertEqual(new("tsc_pretty_baseline", "tsc_pretty_removed_one"), [])


class LocationShifts(unittest.TestCase):
    def test_rust_arrow_location_shift(self):
        # --> src/main.rs:3:18 becomes --> src/main.rs:6:18
        self.assertEqual(new("cargo_baseline", "cargo_shift"), [])

    def test_eslint_stylish_location_shift(self):
        # 1:7 / 2:1 / 4:12 become 4:7 / 5:1 / 7:12
        self.assertEqual(new("eslint_baseline", "eslint_shift"), [])

    def test_ruff_arrow_location_shift(self):
        self.assertEqual(new("ruff_baseline", "ruff_shift"), [])

    def test_mypy_inline_location_shift(self):
        self.assertEqual(new("mypy_baseline", "mypy_shift"), [])

    def test_dart_inline_location_shift(self):
        # `lib/a.dart:3:14 - ...`: position not followed by a colon
        self.assertEqual(new("dart_baseline", "dart_shift"), [])

    def test_tsc_paren_location_shift(self):
        # src/a.ts(1,7) / (2,7) become (3,7) / (4,7)
        self.assertEqual(new("tsc_baseline", "tsc_shift"), [])

    def test_ruff_line_reference_in_message_shift(self):
        # "Redefinition of unused `os` from line 1" becomes "... from line 2"
        self.assertEqual(new("ruff_lineref_baseline", "ruff_lineref_shift"), [])

    def test_mypy_line_reference_in_message_shift(self):
        # 'Name "f" already defined on line 5' becomes '... on line 6'
        self.assertEqual(new("mypy_lineref_baseline", "mypy_lineref_shift"), [])

    def test_pre_existing_problem_on_a_line_the_fix_edited_in_place(self):
        # `return a == 1;` -> `return Number(a) == 1;`: eqeqeq still fires on the same line.
        self.assertEqual(new("eslint_baseline", "eslint_edit_in_place"), [])

    def test_fix_that_reindents_lines_with_pre_existing_problems(self):
        # Wrapping two F841 lines in try/except re-indents them: a.py:6:5 / 7:5 -> 7:9 / 8:9.
        self.assertEqual(new("ruff_f841_baseline", "ruff_f841_reindent"), [])

    def test_deep_reindent_of_a_short_line(self):
        # `    g()` -> `                g()`: too little text left for similarity alone to pair it.
        msg = 'a.py:{}: error: Call to untyped function "g" in typed context  [no-untyped-call]\nexit=1\n'
        base_src = ["def f(a, b, c) -> None:", "    g()"]
        cur_src = ["def f(a, b, c) -> None:", "    if a:", "        if b:", "            if c:", "                g()"]
        self.assertEqual(new_text(msg.format(2), msg.format(5), {"a.py": base_src}, {"a.py": cur_src}), [])

    def test_deep_reindent_plus_edit_of_a_short_line(self):
        # `    g()` -> `            g(x)`: neither identical (a move) nor similar enough raw to pair.
        msg = 'a.py:{}: error: Call to untyped function "g" in typed context  [no-untyped-call]\nexit=1\n'
        base_src = ["def f(a, b, x) -> None:", "    g()"]
        cur_src = ["def f(a, b, x) -> None:", "    if a:", "        if b:", "            g(x)"]
        self.assertEqual(new_text(msg.format(2), msg.format(4), {"a.py": base_src}, {"a.py": cur_src}), [])

    def test_heavy_in_place_edit_keeps_its_line(self):
        # Same line count, so the rewritten line maps by position even though it's only 72% similar.
        msg = "a.py:{}:5: F841 Local variable `x` is assigned to but never used\nexit=1\n"
        base_src = ["def f(a):", "    x = compute(a)", "    return a"]
        cur_src = ["def f(a):", "    x = compute(a, timeout=5)", "    return a"]
        self.assertEqual(new_text(msg.format(2), msg.format(2), {"a.py": base_src}, {"a.py": cur_src}), [])

    def test_fix_that_edits_the_offending_line_and_inserts_one_beside_it(self):
        # `x = compute(a)` -> `b = a * 2` + `x = compute(a, b)`: F841 on x is the same problem.
        self.assertEqual(new("ruff_f841_baseline", "ruff_f841_edit_and_insert"), [])

    def test_fix_that_sorts_imports(self):
        # `import sys / json / abc` -> `abc / json / sys`: F401 on abc moves from line 3 to 1.
        self.assertEqual(new("ruff_move_baseline", "ruff_move_sorted"), [])

    def test_fix_that_reorders_functions(self):
        # helper() and its [return-value] error move from the top of the file to the bottom.
        self.assertEqual(new("mypy_move_baseline", "mypy_move_reordered"), [])

    def test_position_is_dropped_but_file_is_kept(self):
        base = "src/a.go:3:9: declared and not used: x\nexit=1\n"
        cur = "src/b.go:3:9: declared and not used: x\nexit=1\n"
        self.assertEqual(len(new_text(base, cur)), 1)


class GenuineNewFailures(unittest.TestCase):
    def test_new_rust_diagnostic_is_detected(self):
        # Same header as the pre-existing error (error[E0308]: mismatched types), different problem.
        found = new("cargo_baseline", "cargo_new_error")
        self.assertEqual(len(found), 1)
        self.assertIn("error[E0308]: mismatched types [expected `i32`, found `bool`]", found[0])
        self.assertIn("src/main.rs:1:17", found[0])

    def test_only_the_new_eslint_problem_among_several(self):
        # Adding a line re-pads every stylish row; only the new one may count.
        found = new("eslint_baseline", "eslint_new")
        self.assertEqual(len(found), 1)
        self.assertIn("'alsoUnused' is assigned a value but never used no-unused-vars", found[0])

    def test_only_the_new_ruff_diagnostic_among_several(self):
        found = new("ruff_baseline", "ruff_new")
        self.assertEqual(len(found), 1)
        self.assertIn("`json` imported but unused", found[0])

    def test_only_the_new_mypy_error_among_several(self):
        found = new("mypy_baseline", "mypy_new")
        self.assertEqual(len(found), 1)
        self.assertIn("[assignment]", found[0])

    def test_only_the_new_dart_warning_among_several(self):
        found = new("dart_baseline", "dart_new")
        self.assertEqual(len(found), 1)
        self.assertIn("'alsoUnused'", found[0])

    def test_only_the_new_tsc_error_across_files(self):
        # One a.ts error removed (the other shifts), one new error in b.ts; pretty summaries change.
        found = new("tsc_pretty_baseline", "tsc_pretty_new")
        self.assertEqual(len(found), 1)
        self.assertIn("error TS2322: Type 'number' is not assignable to type 'string'.", found[0])
        self.assertTrue(found[0].endswith("@ src/b.ts:2:14"), found[0])

    def test_fix_removes_one_error_and_adds_an_identical_one(self):
        # tsc: same file, same message, count unchanged (2 -> 2). The new one is on a line the fix added.
        found = new("tsc_baseline", "tsc_swap_same_message")
        self.assertEqual(len(found), 1)
        self.assertIn("src/a.ts(3,7)", found[0])

    def test_fix_rewrites_a_block_and_reintroduces_the_same_problem(self):
        # eslint eqeqeq: the old `==` is fixed, a new `==` is written in the same diff hunk.
        found = new("eslint_baseline", "eslint_swap_same_message")
        self.assertEqual(len(found), 1)
        self.assertIn("Expected '===' and instead saw '=='", found[0])
        self.assertIn("src/a.js:7:12", found[0])

    def test_fix_replaces_the_problem_line_with_a_different_problem(self):
        # unused `x` deleted, unused `z` written in the same rewritten block
        found = new("ruff_f841_baseline", "ruff_f841_swap")
        self.assertEqual(len(found), 1)
        self.assertIn("Local variable `z`", found[0])

    def test_moved_code_excuses_only_itself(self):
        # helper() moved (its error excused) and helper2() added with an identical error and line text.
        found = new("mypy_move_baseline", "mypy_move_plus_copy")
        self.assertEqual(len(found), 1)
        self.assertIn("[return-value]", found[0])

    def test_deleted_line_cannot_excuse_a_problem_on_a_line_the_fix_kept(self):
        # `return n` at line 2 (flagged) is deleted; the untouched `return n` at line 6 becomes
        # flagged. Same text and message, but line 6 was kept, not moved: it's new.
        msg = 'a.py:{}: error: Incompatible return value type (got "int", expected "str")  [return-value]\n'
        base_src = ["def h(n: int) -> str:", "    return n", "", "", "def g(n):", "    return n"]
        cur_src = ["", "", "def g(n: int) -> str:", "    return n"]  # h() deleted, g() annotated
        found = new_text(msg.format(2) + "exit=1\n", msg.format(4) + "exit=1\n", {"a.py": base_src}, {"a.py": cur_src})
        self.assertEqual(len(found), 1, found)

    def test_second_copy_of_an_existing_diagnostic_is_new(self):
        line = 'a.py:{}: error: Incompatible return value type (got "str", expected "int")  [return-value]\n'
        src = ["def f() -> int:", '    return "a"']
        found = new_text(line.format(2) + "exit=1\n", line.format(2) + line.format(4) + "exit=1\n",
                         {"a.py": src}, {"a.py": src + src})
        self.assertEqual(len(found), 1)
        self.assertIn("@ a.py:4", found[0])

    def test_rust_warning_is_detected(self):
        found = new("cargo_warn_removed_one", "cargo_warn_baseline")
        self.assertEqual(len(found), 1)
        self.assertIn("unused variable: `z`", found[0])


class RemovedDiagnostics(unittest.TestCase):
    def test_removing_a_ruff_diagnostic_is_not_a_failure(self):
        # "Found 2 errors." -> "Found 1 error."
        self.assertEqual(new("ruff_baseline", "ruff_removed_one"), [])

    def test_removing_an_eslint_problem_is_not_a_failure(self):
        self.assertEqual(new("eslint_baseline", "eslint_removed_one"), [])

    def test_clearing_mypy_is_not_a_failure(self):
        # "Found 1 error ..." -> "Success: no issues found in 1 source file"
        self.assertEqual(new("mypy_baseline", "mypy_cleared"), [])


class WithoutSources(unittest.TestCase):
    """When a file's two versions can't be read, matching falls back to file + message."""

    def test_shifts_still_pass(self):
        for base, cur in [("cargo_baseline", "cargo_shift"), ("eslint_baseline", "eslint_shift"),
                          ("ruff_lineref_baseline", "ruff_lineref_shift"), ("tsc_pretty_baseline", "tsc_pretty_removed_one")]:
            with self.subTest(pair=(base, cur)):
                self.assertEqual(nf.new_failures(run(base), run(cur), NoSources()), [])

    def test_new_diagnostics_still_found(self):
        self.assertEqual(len(nf.new_failures(run("cargo_baseline"), run("cargo_new_error"), NoSources())), 1)

    def test_identical_message_swap_is_the_known_blind_spot(self):
        self.assertEqual(nf.new_failures(run("tsc_baseline"), run("tsc_swap_same_message"), NoSources()), [])


class ExitStatus(unittest.TestCase):
    def test_passing_to_failing_without_a_located_diagnostic(self):
        base = "Checked 12 files.\nexit=0\n"
        cur = "Error: Cannot find module 'eslint-plugin-foo'\nexit=2\n"
        found = new_text(base, cur)
        self.assertTrue(found[0].startswith("check now fails (exit=2, baseline exit=0)"))
        self.assertIn("  Error: Cannot find module 'eslint-plugin-foo'", found)

    def test_failing_check_that_stops_reporting_diagnostics(self):
        cur = "thread 'main' panicked at library/core/src/panicking.rs\nexit=101\n"
        found = nf.new_failures(run("cargo_baseline"), nf.parse(cur), NoSources())
        self.assertIn("reports no diagnostics", found[0])

    def test_unlocated_changes_alone_do_not_block_a_still_failing_check(self):
        base = "a.py:3: error: x  [misc]\nFound 1 error in 1 file (checked 1 source file)\nexit=1\n"
        cur = "a.py:3: error: x  [misc]\nFound 1 error in 1 file (checked 2 source files)\nexit=1\n"
        self.assertEqual(new_text(base, cur), [])


class Limits(unittest.TestCase):
    def test_warning_unmasked_by_removing_an_error_is_reported(self):
        # rustc skips lints while type errors exist, so the baseline never listed the
        # `x` warning. Output alone can't prove it pre-existed; it is reported and the
        # fix reviewer judges it.
        found = new("cargo_baseline", "cargo_error_removed")
        self.assertEqual(len(found), 1)
        self.assertIn("unused variable: `x`", found[0])

    def test_source_text_with_caret_is_not_a_label(self):
        block = ("error[E0369]: no implementation for `A ^ B`\n --> src/main.rs:{}:13\n  |\n"
                 "{} |     let c = a ^ b;\n  |             - ^ - B\n  |             |\n  |             A\n\n")
        base = block.format(3, 3) + "exit=101\n"
        identity = nf.parse(base).diagnostics[0].identity
        self.assertTrue(identity.endswith("[- B]"), identity)  # the caret row's label, not `b;`


class Cli(unittest.TestCase):
    """The script as SKILL.md runs it: from the repo, baseline = HEAD, current = working tree."""

    def repo(self, baseline: str, current: str, sub: str = "") -> Path:
        """Temp repo: baseline tree committed, current tree in the working copy, sources under `sub`."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", str(d)], check=True)
        shutil.copytree(FIXTURES / f"{baseline}.src", d / sub, dirs_exist_ok=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-qm", "baseline"], check=True)
        shutil.copytree(FIXTURES / f"{current}.src", d / sub, dirs_exist_ok=True)
        for name, fixture in (("baseline.txt", baseline), ("current.txt", current)):
            text = (FIXTURES / f"{fixture}.txt").read_text()
            (d / name).write_text(text.replace("src/", sub + "src/") if sub else text)
        return d

    def cli(self, cwd, baseline="baseline.txt", current="current.txt"):
        return subprocess.run([sys.executable, str(SCRIPT), baseline, current], cwd=cwd, capture_output=True, text=True)

    def test_pass_exits_zero_with_no_output(self):
        p = self.cli(self.repo("cargo_two_errors", "cargo_one_error_removed"))
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_paths_relative_to_a_parent_of_the_check_directory(self):
        # cargo run in a workspace member prints workspace-root paths (crates/a/src/...);
        # they must still resolve, or the same-message swap would fall back and be missed.
        d = self.repo("tsc_baseline", "tsc_swap_same_message", sub="crates/a/")
        p = self.cli(d / "crates" / "a", str(d / "baseline.txt"), str(d / "current.txt"))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("crates/a/src/a.ts(3,7)", p.stdout)

    def test_identical_message_swap_is_caught_through_git(self):
        p = self.cli(self.repo("tsc_baseline", "tsc_swap_same_message"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("src/a.ts(3,7)", p.stdout)

    def test_new_failure_exits_one_and_prints_it(self):
        p = self.cli(self.repo("cargo_baseline", "cargo_new_error"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("found `bool`", p.stdout)

    def test_missing_exit_line_exits_two(self):
        p = self.cli(FIXTURES, "cargo_baseline.txt", str(SCRIPT))
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
