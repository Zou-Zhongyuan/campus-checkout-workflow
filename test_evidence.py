import json
from pathlib import Path
import unittest

from evidence.probes import curve
from evidence.records import summarize


class Evidence(unittest.TestCase):
    def test_key_scope_and_first_binding(self):
        sample = [("a","x",p,"t",str(i)) for i,p in enumerate([1,2,2,1])]
        sample += [("b","x",1,"t","0")]
        d = summarize(sample)
        self.assertEqual(d["keys"]["label"]["excess_rows"],3)
        self.assertEqual(d["keys"]["label_value_time"]["excess_rows"],2)
        self.assertEqual(d["keys"]["id"]["excess_rows"],0)
        self.assertEqual((d["same_as_first"],d["different_from_first"]),(1,2))

    def test_report_conservation(self):
        data=json.loads(Path(__file__).with_name("evidence").joinpath("records.json").read_bytes())
        for key, count in [("bpi2019",1595923),("retail1",525461),("retail2",541910)]:
            row=data[key]
            self.assertEqual(row["rows"],count)
            self.assertEqual(row["keys"]["id"]["distinct"],count)
            for col in row["keys"].values():
                self.assertEqual(col["distinct"]+col["excess_rows"],count)
                self.assertLessEqual(col["affected_cases"],col["excess_rows"])
                self.assertLessEqual(col["excess_rows"],col["tied_pairs"])

    def test_greedy_keeps_ties_and_uniform_mean(self):
        result=curve([3,5,24])
        self.assertEqual(result["curve"][1]["optima"],3)
        self.assertEqual(result["curve"][2]["random_mean"],round(11/3,6))
        self.assertEqual(result["min_for_ceiling"],3)
