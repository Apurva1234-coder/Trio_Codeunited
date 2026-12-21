"""Compare investigation instructions with fixed saved extractions in isolated projects."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluate_intelligence import _run_persisted_approach

from app import main as api
from app.ai import provider
from app.schemas import AnalysisCandidate

BASELINE_PROMPT_COMMIT = "3d122441146e580196f692e8ba22e785d4124688"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--limit', type=int, default=11)
    parser.add_argument('--case')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    paths = ['run-20261221T105700Z.json', 'run-20261221T105734Z.json',
             'run-20261221T105645Z.json', 'run-20261220T135728Z.json', 'run-20261220T135925Z.json']
    cases = []
    for name in paths:
        saved = json.loads((root/'docs/evaluation/results'/name).read_text())
        dataset = json.loads((root/saved['dataset']).read_text())
        by_id = {c['id']: c for c in dataset}
        for record in saved['results']:
            if record.get('gemini_candidate') and record['id'] in by_id:
                cases.append((by_id[record['id']], AnalysisCandidate.model_validate(record['gemini_candidate'])))
    prior = subprocess.check_output(
        ['git', 'show', f'{BASELINE_PROMPT_COMMIT}:backend/app/ai/harness/tasks/gap_investigation.md'],
        cwd=root,
        text=True,
    )
    current = provider.gap_investigation_instructions()
    old_text = (root/'backend/app/ai/harness/tasks/gap_investigation.md').read_text()
    baseline = current.replace(old_text, prior)
    original = api.investigate_gaps_with_gemini
    report = {'baseline_prompt_commit': BASELINE_PROMPT_COMMIT,
              'instruction_variants': {'baseline': baseline, 'scenario': current},
              'protocol': 'Development comparison. Same saved initial extraction, current persistence and model for each pair. Only supplemental instructions vary. No new extraction calls. No human accuracy score.',
              'cases': []}
    for case, initial in [c for c in cases if not args.case or c[0]["id"] == args.case][:args.limit]:
        row = {'id': case['id'], 'source': case['source'], 'variants': []}
        for label, instructions in [('baseline', baseline), ('scenario', current)]:
            run = {'variant': label}
            async def capture(*inputs, run=run):
                result = await original(*inputs)
                run['supplemental'] = result[0].model_dump(mode='json')
                run['usage'] = dict(zip(['model','input_tokens','output_tokens','latency_ms','provider_requests'], result[1:]))
                return result
            try:
                with patch.object(provider, 'gap_investigation_instructions', lambda instructions=instructions: instructions), patch.object(api, 'investigate_gaps_with_gemini', capture):
                    run['persisted'] = _run_persisted_approach(case, 'Hybrid', initial.model_copy(deep=True), include_supplemental_gap_pass=True)
            except (ValueError, RuntimeError) as exc:
                run['error'] = type(exc).__name__
            row['variants'].append(run)
        report['cases'].append(row)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n')
        print(case['id'], [(v['variant'], v.get('error', 'completed')) for v in row['variants']], flush=True)


if __name__ == '__main__':
    main()
