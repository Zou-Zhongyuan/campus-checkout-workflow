"""Compare a shared probe set with label-specific sets and adaptive trees."""
import argparse
import json
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent


def optimize(rows, ids):
    # Retain one representative of each full observation class.
    representatives = tuple(sorted({rows[i]:i for i in ids}.values()))
    probes = range(len(rows[0]))
    pairs = list(combinations(representatives, 2))
    coverage = [sum(1 << i for i,(a,b) in enumerate(pairs) if rows[a][j] != rows[b][j])
                for j in probes]
    target = (1 << len(pairs)) - 1

    def covers(chosen):
        mask = 0
        for j in chosen:
            mask |= coverage[j]
        return mask == target

    @lru_cache(None)
    def plan(pool):
        if len(pool) == 1:
            return 0, {'representative':pool[0]}
        best = len(probes) + 1
        strategy = None
        for j in probes:
            branches = defaultdict(list)
            for i in pool:
                branches[rows[i][j]].append(i)
            if len(branches) == 1:
                continue
            children = [plan(tuple(v)) for v in branches.values()]
            depth = 1 + max(t[0] for t in children)
            if depth < best:
                best = depth
                strategy = {'probe':j,'responses':[
                    [key,child[1]] for key,child in zip(branches,children)]}
        return best, strategy

    depth, tree = plan(representatives)
    fixed = next(choice for n in range(depth, len(probes)+1)
                 for choice in combinations(probes,n) if covers(choice))
    return dict(histories=len(ids), observable_classes=len(representatives),
                fixed=len(fixed), example=fixed, adaptive=depth, tree=tree)


def read():
    graph = json.loads((HERE.parent/'results/histories.json').read_bytes())
    raw = json.loads((HERE.parent/'external/results.json').read_bytes())['profiles']
    labels = defaultdict(list)
    for i,state in enumerate(graph['states']):
        labels[state['order']+'/'+state['payment']].append(i)
    rows = {name:[tuple(tuple(cell[:2]) for cell in prof['matrix'][i:i+18])
                  for i in range(0,len(prof['matrix']),18)] for name,prof in raw.items()}
    return labels, rows


def study():
    labels, inputs = read()
    return {name:{label:optimize(rows,ids) for label,ids in labels.items()}
            for name, rows in inputs.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    data = study()
    raw = (json.dumps(data,sort_keys=True,separators=(',',':'))+'\n').encode()
    file = HERE/'plans.json'
    if args.check:
        if file.read_bytes() != raw:
            raise SystemExit('Plan mismatch')
    else:
        file.write_bytes(raw)
    print(list(data['node_core']))
    for k, groups in data.items():
        print(k, [(d['fixed'],d['adaptive'],d['observable_classes']) for d in groups.values()])
