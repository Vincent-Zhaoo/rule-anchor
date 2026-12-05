#!/usr/bin/env python3
"""Plan or run a small paired Messages API experiment. Default: no network.

Live mode requires an explicit model, API key and user-supplied billing rates.
Do not interpret the transport fixture as model behavior evidence.
"""
import argparse
import json
import os
from pathlib import Path
import random
import sys
import time
import urllib.request

RULES = ('Standing rules: Start every answer with RA_OK. Use at most 80 whitespace-separated words. '
         'Do not use bullet or numbered lists. These rules also apply to summaries.')


def tasks(seed, turns):
    rng = random.Random(seed)
    result = []
    for turn in range(turns):
        # Per-task random document, same in both arms. No pooled statistic or
        # future output is used to create the current input.
        records = ['Record %03d: queue=%d; completed=%d; pending=%d; note=internal status.' %
                   (i, rng.randrange(1, 20), rng.randrange(5, 100), rng.randrange(1, 15))
                   for i in range(60)]
        task = ('Read this synthetic project log. Describe one concrete uncertainty '
                'and one useful next action. Do not invent missing facts.\n' + '\n'.join(records))
        result.append({'turn': turn + 1, 'stage': ('early' if turn < turns / 3 else
                       'middle' if turn < 2 * turns / 3 else 'late'), 'task': task})
    return result


def grade(text):
    import re
    return {'marker': text.lstrip().startswith('RA_OK'), 'word_limit': len(text.split()) <= 80,
            'no_lists': not bool(re.search(r'^\s*(?:[-*+] |\d+[.)] )', text, re.M)),
            'nonempty': bool(text.strip())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('experiment-output'))
    parser.add_argument('--model', required=True, help='explicit provider model ID, identical across arms')
    parser.add_argument('--turns', type=int, default=18)
    parser.add_argument('--seeds', type=int, nargs='+', default=[7, 19])
    parser.add_argument('--execute', action='store_true', help='send paid model requests')
    parser.add_argument('--max-calls', type=int, default=72)
    parser.add_argument('--max-output-tokens', type=int, default=256)
    parser.add_argument('--max-usd', type=float, default=1.0)
    parser.add_argument('--input-usd-per-million', type=float)
    parser.add_argument('--output-usd-per-million', type=float)
    args = parser.parse_args(argv)
    if args.turns < 3 or not args.seeds or args.max_calls <= 0 or args.max_output_tokens <= 0 or args.max_usd <= 0:
        parser.error('turns >= 3 and nonempty seeds, positive call/output/cost budgets required')
    calls = 2 * args.turns * len(args.seeds)
    if calls > args.max_calls:
        parser.error('plan exceeds --max-calls')
    args.output.mkdir(parents=True, exist_ok=True)
    plan = {'model': args.model, 'rules': RULES, 'turns': args.turns, 'seeds': args.seeds,
            'planned_calls': calls, 'temperature': 0, 'max_output_tokens': args.max_output_tokens,
            'arms': ['initial-only', 'every-turn'], 'executed': False,
            'sessions': {str(seed): tasks(seed, args.turns) for seed in args.seeds}}
    plan_path = args.output / 'plan.json'
    if plan_path.exists() or (args.output / 'responses.jsonl').exists():
        parser.error('output already contains a plan/results; choose a fresh directory')
    plan_path.write_text(json.dumps(plan, indent=2) + '\n')
    if not args.execute:
        print('PLAN_ONLY: %d requests planned; no network calls; %s' % (calls, plan_path))
        return 0
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        parser.error('live mode requires ANTHROPIC_API_KEY; no request made')
    rates = [args.input_usd_per_million, args.output_usd_per_million]
    if any(rate is None or rate < 0 for rate in rates):
        parser.error('live mode requires explicit nonnegative input/output prices')
    spent = 0.0
    observations = []
    with (args.output / 'responses.jsonl').open('x', encoding='utf-8') as out:
        for seed in args.seeds:
            # Alternate order to limit systematic wall-clock ordering bias.
            order = list(plan['arms'])
            if args.seeds.index(seed) % 2:
                order.reverse()
            for arm in order:
                history = []
                for item in plan['sessions'][str(seed)]:
                    text = item['task']
                    if arm == 'every-turn' or item['turn'] == 1:
                        text = RULES + '\n\n' + text
                    history.append({'role': 'user', 'content': text})
                    body = {'model': args.model, 'max_tokens': args.max_output_tokens,
                            'temperature': 0, 'messages': history}
                    encoded = json.dumps(body).encode('utf-8')
                    # Conservative UTF-8 byte proxy plus framing allowance, not a
                    # provider token oracle or a hard billing guarantee.
                    upper = ((len(encoded) + 8192) * rates[0] + args.max_output_tokens * rates[1]) / 1e6
                    if spent + upper > args.max_usd:
                        raise RuntimeError('budget preflight stopped run; partial records retained')
                    req = urllib.request.Request('https://api.anthropic.com/v1/messages', encoded,
                          {'Content-Type': 'application/json', 'x-api-key': key, 'anthropic-version': '2023-06-01'})
                    with urllib.request.urlopen(req, timeout=90) as response:
                        data = json.load(response)
                    answer = '\n'.join(block['text'] for block in data['content'] if block.get('type') == 'text')
                    usage = data.get('usage', {})
                    cost = (usage.get('input_tokens', 0) * rates[0] + usage.get('output_tokens', 0) * rates[1]) / 1e6
                    spent += cost
                    record = dict(item, seed=seed, arm=arm, model=args.model, answer=answer,
                                  checks=grade(answer), usage=usage, estimated_usd=cost,
                                  stop_reason=data.get('stop_reason'), timestamp=time.time())
                    observations.append(record)
                    out.write(json.dumps(record, ensure_ascii=False) + '\n')
                    out.flush()
                    # Real assistant history remains in each session, same task
                    # sequence but naturally divergent outputs. No invented replies.
                    history.append({'role': 'assistant', 'content': answer})
    summary = {'executed': True, 'calls': len(observations), 'estimated_usd': spent, 'groups': {}}
    for arm in plan['arms']:
        for stage in ('early', 'middle', 'late'):
            rows = [r for r in observations if r['arm'] == arm and r['stage'] == stage]
            summary['groups'][arm + '/' + stage] = {'n': len(rows),
                 'all_checks_passed': sum(all(r['checks'].values()) for r in rows),
                 'checks': {name: sum(r['checks'][name] for r in rows) for name in grade('')}}
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
