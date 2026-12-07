import csv
import tempfile
import unittest
from pathlib import Path

from t10.plot_results import CIRCULAR, index_rows, latency_selection, maximum_exceptions


class PlotDataTests(unittest.TestCase):
    def test_stream_selects_trial_one_and_all_shifting_trials(self):
        fields = ("workload algorithm queue trial operation operation_index occupancy_before "
                  "occupancy_after duration_ns copied_elements shifted_elements "
                  "reserved_slots_after capacity_after resize_occurred migration_finished").split()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.csv"
            common = dict(workload="star-4096", algorithm="single", operation="dequeue",
                          operation_index=0, occupancy_before=1, occupancy_after=0,
                          duration_ns=850, copied_elements=0, shifted_elements=0,
                          reserved_slots_after=4, capacity_after=4,
                          resize_occurred="False", migration_finished="True")
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for queue in (*CIRCULAR, "ShiftingArrayQueue"):
                    for trial in ("1", "2"):
                        writer.writerow(dict(common, queue=queue, trial=trial))
                    writer.writerow(dict(common, queue=queue, trial="1", algorithm="multi"))
            traces, shifts = latency_selection(path)
            self.assertEqual(traces["star-4096", CIRCULAR[1]],
                             [(0, 0, 850, 0, 4, 4, False, True)])
            self.assertEqual(shifts["star-4096"], [(1, 0, 850), (1, 0, 850)])

    def test_duplicate_keys_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate key"):
            index_rows([{"workload": "snap"}] * 2, ("workload",))

    def test_maximum_is_taken_across_trials_and_keeps_context(self):
        rows = []
        for case, left, right in (("higher", 70, 80), ("equal", 70, 70), ("lower", 70, 60)):
            for queue, duration in zip(CIRCULAR, (left, right)):
                rows.extend(dict(workload=case, algorithm="single", queue=queue,
                                 duration_ns=str(value), trial=str(trial))
                            for trial, value in enumerate((40, duration), 1))
        result = list(maximum_exceptions(rows))
        self.assertEqual([(r["workload"], r["queue"], r["trial"], r["duration_ns"])
                          for r in result], [("higher", CIRCULAR[0], "2", "70"),
                                             ("higher", CIRCULAR[1], "2", "80")])
