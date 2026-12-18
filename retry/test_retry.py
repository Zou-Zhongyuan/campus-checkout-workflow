"""Checks independent of package installation and report downloads."""
from itertools import combinations
from pathlib import Path
import json
import unittest
from . import plans, ambiguity

HERE = Path(__file__).resolve().parent


class RetryStudies(unittest.TestCase):
    def test_distinct_transcripts(self):
        rows = json.loads(ambiguity.SOURCE.read_bytes())['rows']
        report = json.loads((HERE/'ambiguity.json').read_bytes())
        for library, d in report.items():
            subset = [r for r in rows if r['design'][1:3]==[library,2]
                      and r['design'][4]=='stable']
            pairs = [(a,b) for a,b in combinations(subset,2)
                     if len({p['effect'] for p in a['posts']} - {None}) != len({p['effect'] for p in b['posts']} - {None})]
            self.assertEqual(d['different_effect_pairs'],len(pairs))
            for view,stats in d['views'].items():
                self.assertEqual(stats['different_effect_pairs_lost'],
                                 sum(ambiguity.observed(a,view)==ambiguity.observed(b,view) for a,b in pairs))
            self.assertEqual([x['effects'] for x in d['persistent_503']], [0,1,3])

    def test_independent_minima(self):
        labels,inputs = plans.read()
        report = json.loads((HERE/'plans.json').read_bytes())
        for lib, groups in report.items():
            for label, d in groups.items():
                rows = inputs[lib]
                ids = labels[label]
                signatures = set(rows[i] for i in ids)
                self.assertEqual(len(signatures),d['observable_classes'])
                # Verify the returned tree by replaying every observed path.
                lengths = []
                for i in ids:
                    tree, depth = d['tree'],0
                    while 'probe' in tree:
                        value = list(rows[i][tree['probe']])
                        tree = next(v for k,v in tree['responses'] if k==value)
                        depth += 1
                    self.assertIn(tree['representative'],ids)
                    self.assertEqual(rows[tree['representative']],rows[i])
                    lengths.append(depth)
                self.assertEqual(max(lengths),d['adaptive'])
                def count(probes):
                    return len({tuple(row[j] for j in probes) for row in signatures})
                self.assertEqual(count(d['example']),len(signatures))
                if d['fixed']:
                    self.assertTrue(all(count(c)<len(signatures)
                                        for c in combinations(range(18),d['fixed']-1)))
                # Independent bottom-up feasibility test for bounded query depth.
                pool = frozenset(signatures)
                parts = [{frozenset(r for r in pool if r[j] == v) for v in {r[j] for r in pool}}
                         for j in range(18)]
                seen = {frozenset([v]) for v in pool}
                seen.add(frozenset())
                for depth in range(d['adaptive']):
                    self.assertNotIn(pool,seen)
                    # It suffices to consider reachable intersections.
                    if depth==0:
                        reach = {pool}
                        while True:
                            added = {s & group for s in reach for column in parts for group in column} - reach
                            if not added:
                                break
                            reach.update(added)
                    seen.update({s for s in reach if any(all(s & group in seen for group in col)
                                                         for col in parts)})
                self.assertIn(pool,seen)

    def test_report_aggregates(self):
        data = json.loads((HERE/'reports.json').read_bytes())
        self.assertEqual([r['success_pct'] for r in data['cfpb_request_outcomes']], [94,30,27,17,15])
        self.assertEqual([r['another_pct'] for r in data['cfpb_followup_given_failure']], [75,66,50,29])
        groups = data['gocardless_first_pair']
        self.assertEqual(len(groups),7)
        for stats in groups.values():
            self.assertAlmostEqual(stats['max_one_pct']-stats['zero_retry_pct'],stats['delta_pp'])
