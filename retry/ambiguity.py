"""Count indistinguishable postconditions in matched client scenarios."""
from collections import Counter, defaultdict
from itertools import combinations
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'payments' / 'results.json'


def observed(row, view):
    """No access to the hidden error schedule, effect counter or receipt numbering."""
    end = row['calls'][-1]['outcome']
    trace = tuple((p['key'], p['body_sha256'], p['response']) for p in row['posts'])
    return {'terminal': (end,), 'deliveries': (end, trace),
            'with_policy': (end, trace, row['design'][-1])}[view]


def effect(row):
    return row['posts'][-1]['effects']


def measure(rows, view):
    groups = defaultdict(Counter)
    for row in rows:
        groups[observed(row, view)][effect(row)] += 1
    ambiguous = [v for v in groups.values() if len(v) > 1]
    return {
        'groups': len(groups),
        'ambiguous_groups': len(ambiguous),
        'ambiguous_rows': sum(sum(g.values()) for g in ambiguous),
        'different_effect_pairs_lost': sum(
            a*b for g in ambiguous for a,b in combinations(g.values(), 2)),
        'minimum_errors': sum(sum(g.values()) - max(g.values()) for g in ambiguous),
    }


def study(raw):
    result = {}
    for sdk in ('stripe', 'square'):
        rows = [r for r in raw['rows'] if r['design'][0] in ('automatic','receiver')
                and r['design'][1:3] == [sdk,2] and r['design'][4] == 'stable']
        if len(rows) != 16 or any(len(r['calls']) != 1 for r in rows):
            raise ValueError('Expected 12 standard and four negative controls per client')
        sample = [r for r in rows if r['design'][3] in ('503_before_all','503_after_all')]
        if len({observed(r,'deliveries') for r in sample}) != 1:
            raise ValueError('Counterexample no longer has a common transcript')
        unique = list({(observed(r, 'with_policy'), effect(r)):r for r in rows}.values())
        result[sdk] = {
            'deduplicated':{
                'total':len(unique), 'different_effect_pairs':sum(
                    effect(a) != effect(b) for a,b in combinations(unique, 2)),
                'views':{v:measure(unique,v) for v in ('terminal','deliveries','with_policy')},
            },
            'total':len(rows), 'different_effect_pairs':sum(
                effect(a) != effect(b) for a,b in combinations(rows, 2)),
            'views':{v:measure(rows,v) for v in ('terminal','deliveries','with_policy')},
            'persistent_503':[
                {'schedule':r['design'][3], 'policy':r['design'][-1],
                 'responses':[p['response'] for p in r['posts']], 'effects':effect(r)}
                for r in sample],
        }
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    target = HERE / 'ambiguity.json'
    result = study(json.loads(SOURCE.read_bytes()))
    encoded = (json.dumps(result, sort_keys=True, indent=2)+'\n').encode()
    if args.check:
        if target.read_bytes() != encoded:
            raise SystemExit('Observation study mismatch')
    else:
        target.write_bytes(encoded)
    for name, d in result.items():
        print(name, d['different_effect_pairs'], d['views'])
