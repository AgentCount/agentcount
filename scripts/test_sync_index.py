import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("sync_index", Path(__file__).with_name("sync-index.py"))
sync_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync_index)
check = sync_index.check


def run(run_id, **over):
    row = {
        "run_id": run_id, "chain": "op", "started_at": "2027-01-01T00:00:00Z",
        "finished_at": "2027-01-01T01:00:00Z", "agent_count": 10, "swept": 10,
        "archive": f"{run_id}.tar.zst", "archive_sha256": "a" * 64,
    }
    return {**row, **over}


class Check(unittest.TestCase):
    def test_added_runs_are_fine(self):
        self.assertEqual(check([run("a")], [run("b"), run("a")]), [])

    def test_an_identical_list_is_fine(self):
        self.assertEqual(check([run("a")], [run("a")]), [])

    def test_a_missing_run_is_refused(self):
        self.assertIn("a", check([run("a"), run("b")], [run("b")])[0])

    def test_a_changed_run_is_refused(self):
        self.assertEqual(len(check([run("a")], [run("a", agent_count=11)])), 1)

    def test_an_empty_list_is_refused(self):
        self.assertTrue(check([run("a")], []))

    def test_something_that_is_not_a_list_of_runs_is_refused(self):
        self.assertTrue(check([run("a")], {"error": "no"}))
        self.assertTrue(check([run("a")], ["a"]))

    def test_a_run_listed_twice_is_refused(self):
        self.assertTrue(check([], [run("a"), run("a")]))

    def test_a_new_run_without_a_hash_or_an_end_is_refused(self):
        self.assertTrue(check([], [run("a", archive_sha256="")]))
        self.assertTrue(check([], [run("a", finished_at=None)]))


if __name__ == "__main__":
    unittest.main()
