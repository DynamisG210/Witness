"""Run the frozen search harness with the Witness author view (any arm in lean.ARMS).

Everything below the author is unchanged: the same native candidate admission, one immediate
full-DEV evaluation per decision, CPU leases, budgets, the pinned model and reasoning effort, and the delivery rule.
Only the outgoing request is replaced and the author's reply is translated into one ordinary
native GENERATE_NEW (any measured parent) or FINALIZE (abstain) before native admission.
"""
import copy
import json
import os
from pathlib import Path
import re
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FORK = Path(os.environ['WITNESS_HARNESS'])  # the search harness (not part of this release)
sys.path[:0] = [str(HERE), str(FORK / 'confirmation'), str(FORK)]

import lean  # noqa: E402
from stage import MODEL, canonical, digest, load  # noqa: E402
EFFORT = os.environ.get('MECH_OPEN_EFFORT', 'low')


def is_algotune(config):
    return str((config.get('task_contract') or {}).get('task', '')).startswith('AlgoTune: ')


def analysis_module(config):
    """The analysis sandbox of a program board: ale_analysis, or its AlgoTune counterpart."""
    import importlib
    return importlib.import_module('at_analysis' if is_algotune(config) else 'ale_analysis')


# Three independent openings (open_alefirst3e): decisions 1-3 each propose a program from P0 without seeing one another;
# from decision 4 on the author sees P0, the best opening and everything measured since.
def route_observations(loop, index):
    """Control the author view only. Native observations, costs and delivery remain intact."""
    rows = loop.observations
    n = index - int('first2_refused' in loop.__dict__)
    if n <= 3:
        return rows[:1], {'opening_slot': n}
    if not hasattr(loop, 'route_choice'):
        valid = [j for j, row in enumerate(rows) if row.get('eligible_for_frontier')]
        sign = 1 if loop.config['minimize'] else -1
        pick = min(valid, key=lambda j: sign*rows[j]['fitness']) if valid else 0
        loop.route_choice = (len(rows), pick)
    end, pick = loop.route_choice
    visible = rows[:1] + ([rows[pick]] if pick else []) + rows[end:]
    return visible, {'opening_slot': None, 'chosen_observation': pick,
                     'chosen_source': rows[pick]['program_id'], 'opening_observations': end-1}


def route_prompt(original, slot):
    # All three slots start from the same measured placeholder. Only the first can use a precheck.
    text = original.replace('the first real program of the search', 'one of three independent proposals from P0')
    text = text.replace('Later decisions will refine this program, so build it to be improved.',
                        'The best measured proposal will be available for improvement.')
    text = text.replace('the following steps use the search\'s own JSON\nreply format.',
                        'follow the reply format shown on each new step.')
    if slot != 1:
        head, rest = text.split('Before it is evaluated', 1)
        text = head + 'This proposal is evaluated as submitted, without a precheck or refund.\n\nReply format' + rest.split('Reply format',1)[1]
    return text


def lenient(text):
    """Accept one JSON object wrapped in prose or a code fence; return None otherwise."""
    if not isinstance(text, str):
        return None
    fence = re.search(r'```(?:json)?\s*(\{.*\})\s*```', text, re.S)
    candidates = [fence.group(1)] if fence else []
    start, end = text.find('{'), text.rfind('}')
    if start >= 0 and end > start:
        candidates.append(text[start:end + 1])
    for item in candidates:
        try:
            value = json.loads(item)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def main():
    template = Path(os.environ['CO_FORK_TEMPLATE'])
    confirm = load(template / 'studies/mechrsi-branching-confirmation/online_entry.py', 'frozen_confirmation')
    native, formal = confirm.native, confirm.formal
    from evolving_bindings import dump
    from paid_admission import FormatRejection, provider_completed
    import research_runtime

    def arm_of(loop):
        arm = loop.config.get('open_arm')
        return lean.BASE_ARM.get(arm, arm) if arm in lean.ARMS else None

    def variant_of(loop):
        return loop.config.get('open_arm')

    class OpenProjection:
        """Placed after Branching in the MRO: wraps the native scoped request and replaces it."""

        def __init__(self, *args, **kwargs):
            self.open_notes, self.open_show, self.open_audit = [], [], []
            self.open_problem, self.open_context = None, None
            super().__init__(*args, **kwargs)
            limit = int(self.config.get('study_evaluation_limit', 13))
            if limit > 13 and formal.TRIALS < limit - 1:
                formal.TRIALS = limit - 1  # N logical decisions for an N-evaluation card

        def record_quality_cost(self, event):
            # Activation check (open_act): an evaluation whose DEV outputs equal its measured
            # parent's on every case refunds its logical decision and evaluation, at most 4 times.
            if (event == 'EVALUATION_TERMINAL' and arm_of(self) == 'open_act' and len(self.observations) > 1):
                obs = self.observations[-1]
                refunds = getattr(self, 'open_refunds', None)
                if refunds is None:
                    refunds = self.open_refunds = []
                program = self.programs[obs['program_id']]
                parents = program.get('occurrences', [{}])[0].get('parents') or []
                parent = next((o for o in self.observations if parents and o['program_id'] == parents[0]), None)
                if (len(refunds) < 4 and obs['observation_id'] not in [r['observation'] for r in refunds]
                        and parent is not None and obs.get('eligible_for_frontier') and parent.get('eligible_for_frontier')
                        and [r['cost'] for r in obs['raw_rows']] == [r['cost'] for r in parent['raw_rows']]):
                    formal.TRIALS += 1
                    refunds.append(dict(observation=obs['observation_id'], parent=parents[0], trials=formal.TRIALS))
                    dump(self.output / 'OPEN_ACT_REFUNDS.json', refunds)
            return super().record_quality_cost(event)

        def save_open(self):
            dump(self.output / 'OPEN_ROUTES.json', self.open_audit)
            dump(self.output / 'OPEN_NOTES.json', self.open_notes)
            dump(self.output / 'BRANCH_ROUTES.json', self.branch_slots)

        def call_policy(self):
            arm = arm_of(self)
            if arm is None:
                return super().call_policy()
            payload = self.policy.payload

            def transform(*args, **kwargs):
                wire = payload(*args, **kwargs)
                index = self.policy.calls + 1
                slot = self.branch_slots[-1]
                assert digest(canonical(wire)) == slot['logical_payload_sha256']
                used = sum(row['kind'] == 'EVALUATION' for row in self.budget.entries)
                left = self.config['study_evaluation_limit'] - used
                last_parent = self.branch_slots[-2]['assigned_parent'] if len(self.branch_slots) > 1 else None
                config = self.config
                lean.CPP_TASK = lean.is_ale(self.config)
                lean.set_domain('algotune' if is_algotune(self.config) else 'contest')
                if arm in ('open_diag', 'open_diag2', 'open_mca', 'open_diagx', 'open_diags', 'open_diagi', 'open_procd', 'open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab') or lean.is_ale(self.config):
                    # Residual diagnostics need the measured per-row predictions, kept in the evaluation receipts.
                    kept = {}
                    for receipt in sorted((self.output.parent / 'evaluations').glob('*/RESULT.json')):
                        row = json.loads(receipt.read_bytes())
                        if row.get('raw_rows') and ('predictions' in row['raw_rows'][0] or 'score' in row['raw_rows'][0]):
                            kept[row['source_sha256']] = row['raw_rows']
                    config = dict(self.config, diag_predictions=kept)
                if arm == 'open_mca':
                    config['mechanism_account'] = self.mechanism_account(config)
                if arm in ('open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab'):
                    config['analysis_notebook'] = [dict(n=k + 1, purpose=e.get('purpose'), output=(e.get('text') or e.get('error') or '')[:600])
                                                   for k, e in enumerate(self.__dict__.get('tool_log', []))]
                    config['analysis_output'] = self.run_analysis(config, with_fit=arm == 'open_labf',
                                                                  with_history=arm == 'open_labh' or variant_of(self) == 'open_labnlh', with_probe=arm == 'open_labp',
                                                                  classification=arm == 'open_labml', ale=arm == 'open_alelab')
                if arm == 'open_diagx':
                    config['extrapolation_check'] = self.extrapolation_check(config)
                visible, route = self.observations, {}
                last_problem = self.open_problem
                if variant_of(self) == 'open_alefirst3e':
                    continuing = hasattr(self, 'route_choice')
                    visible, route = route_observations(self, index)
                    if route['opening_slot'] in (2, 3) or (not continuing and not route['opening_slot']):
                        last_problem = None
                    if route['opening_slot']:
                        config = dict(config, analysis_output=None, analysis_notebook=[])
                view, aliases, shown = lean.build_view(
                    arm=arm, config=config, observations=visible, programs=self.programs,
                    feedback=self.method_feedback or [], notes=self.open_notes, show=self.open_show,
                    decision_index=index, decisions_total=formal.TRIALS, evaluations_left=left,
                    last_parent=last_parent, last_problem=last_problem, minimize=self.config['minimize'])
                variant = variant_of(self)
                if variant in lean.Q_ARMS:
                    q = self.__dict__.setdefault('q_state', dict(since_eval=0, total=0))
                    view['budget'] = dict(evaluation=used, of=self.config['study_evaluation_limit'] - 1,
                                          evaluations_left_including_this=left,
                                          analysis_only_left_now=max(0, min(lean.Q_PER_EVALUATION - q['since_eval'], lean.Q_TOTAL_BY.get(variant, lean.Q_TOTAL) - q['total'])),
                                          analysis_only_left_in_search=max(0, lean.Q_TOTAL_BY.get(variant, lean.Q_TOTAL) - q['total']))
                if variant in lean.Q_ARMS and variant == 'open_alemfirst':
                    view['budget']['phase'] = 'analysis' if self.q_state['since_eval'] == 0 else 'program'
                if variant == 'open_aledelta' and self.observations:
                    valid = [o for o in self.observations if o.get('eligible_for_frontier')]
                    latest = self.observations[-1]
                    if valid and latest.get('eligible_for_frontier'):
                        key = (lambda o: o['fitness']) if self.config['minimize'] else (lambda o: -o['fitness'])
                        best = min(valid, key=key)
                        best = next(o for o in valid if o['fitness'] == best['fitness'])
                        reference = best
                        if best['program_id'] == latest['program_id']:
                            earlier = [o for o in valid if o['observation_id'] != latest['observation_id']]
                            reference = None
                            if earlier:
                                reference = min(earlier, key=key)
                                reference = next(o for o in earlier if o['fitness'] == reference['fitness'])
                        if reference is not None and reference['program_id'] != latest['program_id']:
                            change = lean.case_change(config, latest, reference)
                            if change is not None:
                                view['case_change'] = dict(latest=aliases[latest['program_id']], against=aliases[reference['program_id']], **change)
                if variant in ('open_alemca', 'open_alemcs'):
                    account = self.ale_mechanism_account(config)
                    if account and account['program_id'] in aliases.by_pid:
                        view['mechanism_account'] = dict(
                            program=aliases[account['program_id']], mean_score=account['mean_score'], mechanisms=account['mechanisms'],
                            tests=[dict({k: v for k, v in t.items() if k != 'program_id'}, on=aliases[t['program_id']])
                                   for t in account['tests'][-lean.ALEMCA_SHOWN:] if t['program_id'] in aliases.by_pid])
                if variant in ('open_labmca', 'open_labmcaq'):
                    account = self.mechanism_account(config)
                    if account and account['program_id'] in aliases.by_pid:
                        view['mechanism_account'] = dict(
                            program=aliases[account['program_id']], nmse=account['nmse'], mechanisms=account['mechanisms'],
                            tests=[dict(test=t['test'], on=aliases[t['program_id']], nmse_before=t['nmse_before'],
                                        nmse_with=t['nmse_with'], method=t['method'], **({'error': t['error']} if t.get('error') else {}))
                                   for t in account['tests'][-lean.MCA_SHOWN_TESTS:] if t['program_id'] in aliases.by_pid])
                if variant == 'open_labx':
                    check = self.extrapolation_check(config)
                    best_id = check and check['program_id']
                    if check and best_id in aliases.by_pid:
                        view['extrapolation_check'] = dict(program=aliases[best_id], nmse=check['nmse'], by_input=check['by_input'])
                if variant in ('open_aleinst', 'open_aleautoinst'):
                    traces = self.program_traces(view, aliases)
                    if traces:
                        view['program_trace'] = traces
                if variant == 'open_toolnl':
                    view.pop('residual_diagnostics', None)
                if variant in lean.PROC_ARMS:
                    view['experiment_ledger'] = lean.experiment_ledger(self.__dict__.get('proc_rows', []), self.observations, aliases)
                if variant in lean.BUDGET_ARMS:
                    spent = self.tokens_used()
                    view['token_budget'] = dict(limit=lean.TOKEN_LIMIT, used=spent, left=max(0, lean.TOKEN_LIMIT - spent))
                row_variant = dict(variant=variant, budget=view.get('budget'), trace_programs=sorted(view.get('program_trace') or {}),
                                   **({'token_budget': view['token_budget']} if 'token_budget' in view else {}))
                first2 = variant in ('open_alefirst2', 'open_alefirst2e') and len(self.observations) <= 1
                if route:
                    first2 = bool(route['opening_slot'])
                    row_variant.update(route)
                if first2 and self.__dict__.get('first2_refused') and route.get('opening_slot', 1) == 1:
                    view['your_refused_first_program'] = self.first2_refused
                row_variant['first_draft_step'] = first2
                outgoing = dict(wire, instructions=(lean.first2_instructions(self.config['task_contract']) if first2
                                                    else lean.instructions(variant, self.config['task_contract'])),
                                input=json.dumps(view, sort_keys=True, separators=(',', ':')))
                if route.get('opening_slot'):
                    outgoing['instructions'] = route_prompt(outgoing['instructions'], route['opening_slot'])
                if os.environ.get('MECH_OPEN_MODEL'):  # model-generation analysis: another request model (the served id is checked below)
                    outgoing['model'] = os.environ['MECH_OPEN_MODEL']
                self.open_context = dict(aliases=aliases, shown=shown, slot=index)
                row = dict(slot=index, native_rule=slot['rule'], native_parent=slot['assigned_parent'],
                           native_payload=slot['logical_payload_sha256'], wire=digest(canonical(outgoing)),
                           shown=sorted(shown), evaluations_left=left, notes_before=len(self.open_notes),
                           hint=view.get('measured_line_hint'), observations_before=len(self.observations),
                           aliases=dict(aliases.by_alias), **row_variant)
                slot['logical_payload_sha256'] = row['wire']
                self.open_audit.append(row)
                self.save_open()
                return outgoing

            with patch.object(self.policy, 'payload', transform):
                return super().call_policy()

        def tokens_used(self):
            """Input + output tokens of the successful physical calls of this search (reasoning is inside output)."""
            total = 0
            for f in (self.output.parent / 'API_LEDGER.physical').glob('*.response'):
                try:
                    body = json.loads(f.read_bytes())
                except ValueError:
                    continue
                u = body.get('usage') if isinstance(body, dict) else None
                if body.get('status') == 'completed' and isinstance(u, dict):
                    total += int(u.get('input_tokens') or 0) + int(u.get('output_tokens') or 0)
            return total

        def run_analysis(self, config, with_fit=False, with_history=False, with_probe=False, classification=False, ale=False):
            """Run the author's pending analyze() on DEV with the best program's fitted predictions."""
            import numpy as np
            pending, self.tool_pending = getattr(self, 'tool_pending', None), None
            if not pending:
                return getattr(self, 'tool_last', None)
            valid = [o for o in self.observations if o.get('eligible_for_frontier')]
            if not valid:
                return None
            best = min(valid, key=lambda o: o['fitness'] if config['minimize'] else -o['fitness'])
            best = next(o for o in valid if o['fitness'] == best['fitness'])
            rows = (config.get('diag_predictions') or {}).get(best['source_sha256']) or best.get('raw_rows') or []
            if ale:
                count = self.__dict__.setdefault('tool_runs', 0)
                self.tool_runs = count + 1
                folder = self.output.parent / 'analysis' / f'{count:02d}'
                try:
                    ale_analysis = analysis_module(self.config)
                    # The evaluator's own leaves (with OUTPUTS.json); 'evaluations' only keeps copies of the receipts.
                    leaves = sorted((self.output.parent / 'native-evaluations').glob('????-' + best['source_sha256'][:12]))
                    if not leaves:
                        raise ValueError('best program outputs unavailable')
                    cases = ale_analysis.cases_of(config['adapter_config']['data_path'], leaves[0], rows)
                    if variant_of(self) in ('open_aleinst', 'open_aledelta', 'open_aleautoinst'):
                        cases = self.inst_cases(config, best, leaves[0], rows)
                    if variant_of(self) == 'open_alestub' and pending.strip().strip('"').lower() == 'default':
                        pending = lean.DEFAULT_ANALYZE
                    result = ale_analysis.run(config['adapter_config'], folder, pending, cases)
                except Exception as error:  # a failed analysis never stops the search
                    result = dict(text=None, error=type(error).__name__ + ': ' + str(error)[:300], cpu_seconds=0.0)
                out = dict(program_id=best['program_id'], **result)
                self.__dict__.setdefault('tool_log', []).append(dict(purpose=getattr(self, 'tool_purpose', None), **result))
                log = self.output / 'ANALYSIS.json'
                history = json.loads(log.read_bytes()) if log.exists() else []
                history.append(dict(decision=len(self.open_audit) + 1, source=pending, **out))
                dump(log, history)
                self.tool_last = out
                return out
            pred = np.asarray([v for r in rows for v in r.get('predictions', [])], dtype=float)
            cfg = config['adapter_config']
            with np.load(cfg['input']) as d:
                X, y = np.asarray(d['X_train'], float), np.asarray(d['y_train'], float)
                X_dev = np.asarray(d['X_eval'], float) if classification else None
            if classification:
                count = self.__dict__.setdefault('tool_runs', 0)
                self.tool_runs = count + 1
                folder = self.output.parent / 'analysis' / f'{count:02d}'
                aligned, y_dev = lean.class_predictions(config, rows)
                y_dev = np.asarray(y_dev, dtype=float)
                try:
                    import sr_analysis
                    if aligned is None:
                        raise ValueError('best program predictions unavailable')
                    pred = np.asarray(aligned, dtype=float)
                    result = sr_analysis.run_ml(cfg, folder, pending, X, y, X_dev, y_dev, pred)
                except Exception as error:  # a failed analysis never stops the search
                    result = dict(text=None, error=type(error).__name__ + ': ' + str(error)[:300], cpu_seconds=0.0)
                out = dict(program_id=best['program_id'], **result)
                self.__dict__.setdefault('tool_log', []).append(dict(purpose=getattr(self, 'tool_purpose', None), **result))
                log = self.output / 'ANALYSIS.json'
                history = json.loads(log.read_bytes()) if log.exists() else []
                history.append(dict(decision=len(self.open_audit) + 1, source=pending, **out))
                dump(log, history)
                self.tool_last = out
                return out
            names = config['task_contract'].get('variables', '')
            columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
            count = self.__dict__.setdefault('tool_runs', 0)
            self.tool_runs = count + 1
            folder = self.output.parent / 'analysis' / f'{count:02d}'
            try:
                import sr_analysis
                if len(pred) != len(y):
                    raise ValueError('best program predictions unavailable')
                history = None
                if with_history:
                    aliases, kept, history = lean.Aliases(self.observations, config['initial_source_sha256']), config.get('diag_predictions') or {}, {}
                    for o in valid:
                        rows = kept.get(o['source_sha256']) or o.get('raw_rows') or []
                        vec = [v for r in rows for v in r.get('predictions', [])]
                        if len(vec) == len(y):
                            history[aliases[o['program_id']]] = vec
                result = sr_analysis.run(cfg, folder, pending, columns, X, y, pred, with_fit=with_fit, history=history,
                                         best_source=self.programs[best['program_id']]['source'] if with_probe else None)
            except Exception as error:  # a failed analysis never stops the search
                result = dict(text=None, error=type(error).__name__ + ': ' + str(error)[:300], cpu_seconds=0.0)
            out = dict(program_id=best['program_id'], **result)
            self.__dict__.setdefault('tool_log', []).append(dict(purpose=getattr(self, 'tool_purpose', None), **result))
            log = self.output / 'ANALYSIS.json'
            history = json.loads(log.read_bytes()) if log.exists() else []
            history.append(dict(decision=len(self.open_audit) + 1, source=pending, **out))
            dump(log, history)
            self.tool_last = out
            return out

        def leaf_of(self, observation):
            leaves = sorted((self.output.parent / 'native-evaluations').glob('????-' + observation['source_sha256'][:12]))
            return leaves[0] if leaves else None

        def inst_cases(self, config, best, best_leaf, best_rows):
            ale_analysis = analysis_module(self.config)
            frozen = json.loads(Path(config['adapter_config']['data_path']).read_bytes())
            out = []
            programs = [('best', best, best_leaf, best_rows)]
            latest = self.observations[-1]
            if latest['program_id'] != best['program_id'] and latest.get('eligible_for_frontier'):
                rows = (config.get('diag_predictions') or {}).get(latest['source_sha256']) or latest.get('raw_rows') or []
                leaf = self.leaf_of(latest)
                if leaf is not None and rows:
                    programs.append(('latest', latest, leaf, rows))
            for name, obs, leaf, rows in programs:
                outputs = json.loads((Path(leaf) / 'OUTPUTS.json').read_bytes())
                if not (len(frozen) == len(outputs) == len(rows)):
                    raise ValueError(name + ' program outputs unavailable')
                for k, (c, o, r) in enumerate(zip(frozen, outputs, rows)):
                    out.append(dict(program=name, case=k, input=c['input'], output=o['output'], stderr=o['stderr'][-16000:],
                                    trace=lean.parse_trace(o['stderr']), score=r['raw_score'], judge=r['judge'],
                                    message=(o.get('message') or '')[-1000:], time=r['time']))
            return out

        def program_traces(self, view, aliases):
            valid = [o for o in self.observations if o.get('eligible_for_frontier')]
            if not valid:
                return None
            best = min(valid, key=lambda o: o['fitness'] if self.config['minimize'] else -o['fitness'])
            best = next(o for o in valid if o['fitness'] == best['fitness'])
            shown = [best] + ([self.observations[-1]] if self.observations[-1]['program_id'] != best['program_id'] else [])
            out = {}
            for obs in shown:
                leaf = self.leaf_of(obs) if obs.get('eligible_for_frontier') else None
                if leaf is None or not (Path(leaf) / 'OUTPUTS.json').exists():
                    continue
                outputs = json.loads((Path(leaf) / 'OUTPUTS.json').read_bytes())
                summary = lean.trace_summary([lean.parse_trace(o.get('stderr')) for o in outputs])
                truncated = sum('[stderr cut at 64 KB]' in (o.get('stderr') or '') for o in outputs)
                if summary is not None:
                    if truncated:
                        summary['cases_with_stderr_cut'] = truncated
                    out[aliases[obs['program_id']]] = summary
            log = self.output / 'TRACES.json'
            history = json.loads(log.read_bytes()) if log.exists() else []
            history.append(dict(decision=len(self.open_audit) + 1, traces=out))
            dump(log, history)
            return out

        def extrapolation_check(self, config):
            """Refit the best program without each input's low / high tail and score the held-out tail (DEV only)."""
            import sr_evaluator
            valid = [o for o in self.observations if o.get('eligible_for_frontier')]
            if not valid:
                return None
            best = min(valid, key=lambda o: o['fitness'] if config['minimize'] else -o['fitness'])
            best = next(o for o in valid if o['fitness'] == best['fitness'])
            sid, pid = best['source_sha256'], best['program_id']
            cache = self.__dict__.setdefault('_tail_cache', {})
            if sid in cache:
                return cache[sid]
            panels = lean.tail_panels(config, self.output.parent / 'tail-panels')
            source = self.programs[pid]['source']
            by_input, spent = {}, 0.0
            for key, panel in panels.items():
                name, side = key.rsplit(':', 1)
                folder = self.output.parent / 'extrapolation-check' / sid[:16] / key.replace(':', '-')
                done = sorted(folder.glob('*/RESULT.json'))
                try:
                    result = (json.loads(done[0].read_bytes()) if done else
                              sr_evaluator.Adapter(dict(config['adapter_config'], **panel), folder).evaluate(source))
                    spent += float((result.get('receipt') or {}).get('cpu_seconds') or 0.0)
                    value = (float(f"{result['fitness']:.4g}") if result['evidence_kind'] == 'FULL_PROGRAM'
                             and result['fitness'] is not None else None)
                except Exception:  # a failed check never stops the search
                    value = None
                by_input.setdefault(name, {})[side] = value
            out = dict(program_id=pid, nmse=float(f"{best['fitness']:.4g}"), by_input=by_input)
            log = self.output / 'EXTRAPOLATION_CHECK.json'
            history = json.loads(log.read_bytes()) if log.exists() else []
            history.append(dict(decision=len(self.open_audit) + 1, best=sid, cpu_seconds=round(spent, 3), **out))
            dump(log, history)
            cache[sid] = out
            return out

        def ale_mechanism_account(self, config):
            """open_alemca: DEV judging of the best program with each mechanism switch off, and of author settings."""
            import importlib.util
            valid = [o for o in self.observations if o.get('eligible_for_frontier')]
            if not valid:
                return None
            best = min(valid, key=lambda o: o['fitness'])
            best = next(o for o in valid if o['fitness'] == best['fitness'])
            sid, pid = best['source_sha256'], best['program_id']
            spec = importlib.util.spec_from_file_location('alemca_evaluator', config['adapter_module'])
            ev = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ev)
            cpp = ev.unwrap(self.programs[pid]['source'])
            base_rows = lean.ale_rows(config, best)
            cache = self.__dict__.setdefault('_alemca_cache', {})
            ledger = self.__dict__.setdefault('alemca_tests', [])
            root = self.output.parent / 'mechanism-account' / sid[:16]

            def judge(program, folder):
                done = sorted(folder.glob('*/RESULT.json'))
                if done:
                    return json.loads(done[0].read_bytes())
                return ev.Adapter(dict(config['adapter_config']), folder).evaluate(ev.wrap(program))

            def summary(result, key):
                if result.get('evidence_kind') != 'FULL_PROGRAM' or result.get('fitness') is None:
                    return dict(error=(result.get('error') or 'failed')[:300])
                rows = result['raw_rows']
                out = {key: lean.ale_mean(config, result['fitness'])}
                if base_rows and len(base_rows) == len(rows):
                    d = [r['cost'] - b['cost'] for r, b in zip(rows, base_rows)]
                    out.update(better=sum(x < 0 for x in d), worse=sum(x > 0 for x in d), same=sum(x == 0 for x in d))
                bad = sum(r['judge'] != 'ACCEPTED' for r in rows)
                if bad:
                    out['not_accepted'] = bad
                return out

            if sid not in cache:
                rows = []
                for name, _ in lean.mech_switches(cpp)[:lean.ALEMCA_MECHS]:
                    entry = dict(mechanism=name)
                    try:
                        entry.update(summary(judge(lean.set_knobs(cpp, {name: 0}), root / f'without-{name}'), 'mean_score_without'))
                    except Exception as error:  # a failed measurement never stops the search
                        entry['error'] = type(error).__name__
                    rows.append(entry)
                cache[sid] = rows
            pending, self.alemca_pending = getattr(self, 'alemca_pending', []), []
            for n, setting in enumerate(pending):
                entry = dict(test=setting, program_id=pid)
                program = lean.set_knobs(cpp, setting)
                if program is None:
                    known = {k for k, _ in lean.cpp_knobs(cpp)}
                    entry['error'] = 'not numeric constants of the best program: ' + ', '.join(sorted(set(setting) - known))
                else:
                    try:
                        entry.update(summary(judge(program, root / f'test-{len(ledger)}-{n}'), 'mean_score_with'))
                    except Exception as error:
                        entry['error'] = type(error).__name__
                ledger.append(entry)
            out = dict(program_id=pid, mean_score=lean.ale_mean(config, best['fitness']), mechanisms=cache[sid], tests=list(ledger))
            log = self.output / 'MECHANISM_ACCOUNT.json'
            history = json.loads(log.read_bytes()) if log.exists() else []
            history.append(dict(decision=len(self.open_audit) + 1, best=sid, pending=pending, **out))
            dump(log, history)
            return out

        def ale_precheck(self, source):
            """open_alefirst: compile and judge a program on the first PRECHECK_CASES DEV cases (no evaluation).
            Returns None when it passes (or the check itself fails), else the compiler/judge problem text."""
            import hashlib
            import importlib.util
            config = self.config
            spec = importlib.util.spec_from_file_location('alefirst_evaluator', config['adapter_module'])
            ev = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ev)
            cfg = dict(config['adapter_config'])
            root = self.output.parent / 'precheck'
            root.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(json.loads(Path(cfg['data_path']).read_bytes())[:lean.PRECHECK_CASES]).encode()
            path = root / 'cases.json'
            path.write_bytes(raw)
            cfg.update(data_path=str(path), input=str(path), data_sha256=hashlib.sha256(raw).hexdigest())
            log = self.__dict__.setdefault('precheck_log', [])
            entry = dict(attempt=len(log))
            log.append(entry)
            try:
                result = ev.Adapter(cfg, root / f'attempt-{entry["attempt"]}').evaluate(source)
            except Exception as error:  # an infrastructure failure never blocks the search
                entry['infra_error'] = (type(error).__name__ + ': ' + str(error))[:400]
                dump(self.output / 'PRECHECK.json', log)
                return None
            error = result.get('error')
            entry.update(error=error, rows=[dict(judge=r['judge'], time=r['time'], message=r['message'])
                                            for r in result.get('raw_rows') or []])
            problem = None
            if error:
                if error.startswith(('judge did not finish', 'judge worker exit', 'judge returned')):
                    entry['infra_error'] = error[:400]  # the judge, not the program: let the evaluation decide
                else:
                    problem = error[:1500]
            else:
                bad = [[k, r['judge'], r['time'], r['message']] for k, r in enumerate(result['raw_rows']) if r['judge'] != 'ACCEPTED']
                if bad:
                    problem = 'not accepted on cases [index, judge, seconds, message]: ' + json.dumps(bad)[:1400]
            entry['problem'] = problem
            dump(self.output / 'PRECHECK.json', log)
            return problem

        def mechanism_account(self, config):
            """Measured credit of the best program's mechanisms and of the author's pending candidate tests."""
            import numpy as np
            import sr_evaluator
            valid = [o for o in self.observations if o.get('eligible_for_frontier')]
            if not valid:
                return None
            best = min(valid, key=lambda o: o['fitness'] if config['minimize'] else -o['fitness'])
            best = next(o for o in valid if o['fitness'] == best['fitness'])
            sid, pid = best['source_sha256'], best['program_id']
            names = config['task_contract'].get('variables', '')
            columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
            source = self.programs[pid]['source']
            cache = self.__dict__.setdefault('_mca_cache', {})
            ledger = self.__dict__.setdefault('mca_tests', [])
            spent = 0.0

            def refit(program, folder):
                nonlocal spent
                done = sorted(folder.glob('*/RESULT.json'))
                result = (json.loads(done[0].read_bytes()) if done else
                          sr_evaluator.Adapter(dict(config['adapter_config']), folder).evaluate(program))
                spent += float((result.get('receipt') or {}).get('cpu_seconds') or 0.0)
                return result if result['evidence_kind'] == 'FULL_PROGRAM' and result['fitness'] is not None else None

            base = self.output.parent / 'mechanism-account' / sid[:16]
            if sid not in cache:
                rows, variants = [], lean.mechanism_variants(source)
                for k, (term, program) in enumerate(variants):
                    result = refit(program, base / f'without-{k}')
                    rows.append(dict(term=term, nmse_without=float(f"{result['fitness']:.4g}") if result else None))
                weakest = min((k for k, r in enumerate(rows) if r['nmse_without'] is not None),
                              key=lambda k: rows[k]['nmse_without'], default=None)
                cache[sid] = (rows, None if weakest is None else (rows[weakest]['term'], variants[weakest][1]))
            mechanisms, weakest = cache[sid]
            pending, self.mca_pending = getattr(self, 'mca_pending', []), []
            if pending:
                rows = (config.get('diag_predictions') or {}).get(sid) or best.get('raw_rows') or []
                pred = np.asarray([v for r in rows for v in r.get('predictions', [])], dtype=float)
                labels = np.asarray(json.loads(Path(config['adapter_config']['labels']).read_bytes()), dtype=float)
                var = float(np.var(labels)) or 1.0
            for n, expression in enumerate(pending):
                method, program = 'refit', lean.add_term(source, columns, expression)
                if program is None and weakest is not None:
                    program = lean.add_term(weakest[1], columns, expression)
                    method = f'swap (replaces {weakest[0]})'
                if program is None:
                    method, program = 'residual', lean.residual_probe(columns, expression)
                folder = base / f'test-{len(ledger)}-{n}'
                entry = dict(test=expression, program_id=pid, nmse_before=float(f"{best['fitness']:.4g}"), method=method, nmse_with=None)
                try:
                    result = refit(program, folder)
                    if result is None:
                        entry['error'] = 'the expression failed to evaluate'
                    elif method != 'residual':
                        entry['nmse_with'] = float(f"{result['fitness']:.4g}")
                    else:
                        g = np.asarray([v for r in result['raw_rows'] for v in r['predictions']], dtype=float)
                        r = labels - pred
                        if len(g) == len(r) and len(pred) == len(labels) and np.isfinite(g).all() and float(g @ g) > 0:
                            c = float(g @ r) / float(g @ g)
                            entry['nmse_with'] = float(f'{float(np.mean((r - c * g) ** 2)) / var:.4g}')
                        else:
                            entry['error'] = 'the expression gave no usable values'
                except Exception as error:  # a failed probe never stops the search
                    entry['error'] = type(error).__name__
                ledger.append(entry)
            out = dict(program_id=pid, nmse=float(f"{best['fitness']:.4g}"), mechanisms=mechanisms, tests=list(ledger))
            log = self.output / 'MECHANISM_ACCOUNT.json'
            history = json.loads(log.read_bytes()) if log.exists() else []
            history.append(dict(decision=len(self.open_audit) + 1, best=sid, cpu_seconds=round(spent, 3), pending=pending, **out))
            dump(log, history)
            return out


    class OpenApply:
        """Placed before Branching in the MRO: translate the reply, then let native admission run."""

        def apply(self, decision):
            arm = arm_of(self)
            response = getattr(self, '_paid_admission_response', None)
            context, self.open_context = self.open_context, None
            if (arm is None or context is None or response is None or response['decision'] is not decision
                    or not self.open_audit or self.open_audit[-1]['slot'] != context['slot']):
                return super().apply(decision)
            row = self.open_audit[-1]
            receipt = response['receipt']
            if not provider_completed(receipt):
                row['outcome'] = 'PROVIDER_NOT_COMPLETED'
                self.save_open()
                return super().apply(decision)
            reply = decision
            if receipt.get('json_format_failure') or not receipt.get('decision_object_admitted'):
                original = (receipt.get('json_format_failure') or {}).get('original_response')
                parsed = None
                if row.get('first_draft_step'):
                    code = lean.last_cpp_block(original)
                    if code is not None:
                        parsed = dict(source=code)
                        row['first_draft_block'] = len(code)
                if parsed is None:
                    parsed = lenient(original)
                if parsed is None:
                    row['outcome'] = 'JSON_FAILURE'
                    self.open_problem = 'Your last reply was not one parseable JSON object; nothing was evaluated.'
                    self.save_open()
                    return super().apply(decision)
                reply = parsed
                receipt.pop('json_format_failure', None)
                receipt['decision_object_admitted'] = True
                row['lenient_json'] = True
            reply = copy.deepcopy(reply)
            row['reply_keys'] = sorted(reply) if isinstance(reply, dict) else None
            variant = variant_of(self)
            if variant in lean.BUDGET_ARMS:
                spent = self.tokens_used()
                row['tokens_after_reply'] = spent
                if spent > lean.TOKEN_LIMIT:  # this reply crossed the budget: not evaluated, the search stops
                    row['outcome'] = 'TOKEN_BUDGET_EXCEEDED'
                    formal.TRIALS = self.policy.calls
                    row['trials'] = formal.TRIALS
                    decision.clear()
                    decision.update(action='FINALIZE', reason='token budget exceeded', evidence_refs=[])
                    self.save_open()
                    return super().apply(decision)
            if variant in lean.PROC_ARMS and isinstance(reply, dict):
                fields, bad = lean.proc_fields(reply)
                self.__dict__.setdefault('proc_rows', []).append(dict(fields, obs_index=len(self.observations), slot=context['slot']))
                row.update(proc=fields, proc_noncompliant=bad)
            if variant == 'open_labfix' and isinstance(reply, dict):
                ask = reply.pop('analysis', None)
                row['fix_requested'] = ask
                if ask is True or (isinstance(ask, str) and ask.strip().lower() in ('true', 'yes', '1')):
                    reply['analysis'] = lean.FIXED_ANALYZE
            if variant in lean.Q_ARMS and isinstance(reply, dict) and reply.get('submit') is False:
                q = self.__dict__.setdefault('q_state', dict(since_eval=0, total=0))
                analysis = reply.get('analysis')
                tests = reply.get('test') if variant == 'open_labmcaq' else None
                tests = [t for t in tests if isinstance(t, str) and t.strip()] if isinstance(tests, list) else []
                if not (isinstance(analysis, str) and analysis.strip()) and not tests:
                    problem = ('A measurement-only reply needs "analysis" (the source of analyze) or "test" (candidate expressions).'
                               if variant == 'open_labmcaq' else 'An analysis-only reply needs "analysis": the source of analyze.')
                elif q['since_eval'] >= lean.Q_PER_EVALUATION or q['total'] >= lean.Q_TOTAL_BY.get(variant, lean.Q_TOTAL):
                    problem = 'No analysis-only reply is left before this evaluation; submit a program.'
                else:
                    problem = None
                if problem is not None:
                    row.update(outcome='REPLY_REJECTED', code='ANALYSIS_ONLY', error=problem)
                    self.open_problem = 'ANALYSIS_ONLY: ' + problem + ' Nothing was evaluated for that decision.'
                    self.save_open()
                    self._paid_admission_response = None
                    return self.reject_paid_admission(response, FormatRejection('ANALYSIS_ONLY', '$', problem))
                q['since_eval'] += 1
                q['total'] += 1
                self.tool_pending = analysis[:8000] if isinstance(analysis, str) and analysis.strip() else None
                if variant == 'open_labmcaq' and tests:
                    names = self.config['task_contract'].get('variables', '')
                    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
                    self.mca_pending = lean.clean_tests(tests, columns)
                self.tool_purpose = lean.clip(reply['purpose'].strip(), 160) if isinstance(reply.get('purpose'), str) else None
                formal.TRIALS += 1  # no evaluation was used: the logical decision is refunded
                row.update(outcome='ANALYSIS_ONLY', purpose=self.tool_purpose, analysis_requested=True,
                           q_since_eval=q['since_eval'], q_total=q['total'], trials=formal.TRIALS)
                if variant == 'open_labmcaq':
                    row.update(analysis_requested=self.tool_pending is not None, tests=list(getattr(self, 'mca_pending', None) or []))
                self.open_problem = None
                decision.clear()
                decision.update(action='FINALIZE', reason='analysis only', evidence_refs=[])
                self.save_open()
                return super().apply(decision)
            if variant in ('open_aleedit', 'open_alefirst2e', 'open_alefirst3e') and isinstance(reply, dict) and not reply.get('source') and isinstance(reply.get('edits'), list):
                parents = self.observations[:1] if row.get('opening_slot') else self.observations
                valid = [o for o in parents if o.get('eligible_for_frontier')]
                problem = None
                if not valid:
                    problem = 'No measured program to edit yet; send "source".'
                else:
                    key = (lambda o: o['fitness']) if self.config['minimize'] else (lambda o: -o['fitness'])
                    best = min(valid, key=key)
                    best = next(o for o in valid if o['fitness'] == best['fitness'])
                    text = lean.shown_source(self.config, self.programs[best['program_id']]['source'])
                    for k, edit in enumerate(reply['edits'][:40]):
                        find = edit.get('find') if isinstance(edit, dict) else None
                        if not isinstance(find, str) or not find or not isinstance(edit.get('replace'), str):
                            problem = f'edit {k}: needs "find" and "replace" strings.'
                            break
                        if text.count(find) != 1:
                            problem = f'edit {k}: "find" occurs {text.count(find)} times in the best program (needs exactly once).'
                            break
                        text = text.replace(find, edit['replace'])
                    row['edits'] = len(reply['edits'])
                if problem is not None:
                    row.update(outcome='REPLY_REJECTED', code='EDITS', error=problem)
                    self.open_problem = 'EDITS: ' + problem + ' Nothing was evaluated for that decision.'
                    self.save_open()
                    self._paid_admission_response = None
                    return self.reject_paid_admission(response, FormatRejection('EDITS', '$', problem))
                reply = dict(reply, source=text)
            if variant == 'open_alemfirst':
                q = self.__dict__.setdefault('q_state', dict(since_eval=0, total=0))
                refused = q.setdefault('refused', 0)
                if q['since_eval'] == 0 and refused < 2 and q['total'] < lean.Q_TOTAL_BY.get(variant, lean.Q_TOTAL):
                    q['refused'] = refused + 1
                    formal.TRIALS += 1
                    problem = 'This step is an analysis step (budget.phase "analysis"): reply {"submit": false, "analysis": ...}.'
                    row.update(outcome='REPLY_REJECTED', code='ANALYSIS_STEP', error=problem, trials=formal.TRIALS)
                    self.open_problem = 'ANALYSIS_STEP: ' + problem + ' Nothing was evaluated; that decision was refunded.'
                    self.save_open()
                    self._paid_admission_response = None
                    return self.reject_paid_admission(response, FormatRejection('ANALYSIS_STEP', '$', problem))
            if variant in lean.Q_ARMS:
                q = self.__dict__.setdefault('q_state', dict(since_eval=0, total=0))
                q['since_eval'] = 0
                q['refused'] = 0
            if (variant in ('open_alefirst', 'open_alefirst2', 'open_alefirst2e', 'open_alefirst3e') and isinstance(reply, dict) and isinstance(reply.get('source'), str)
                    and reply['source'].strip() and len(self.observations) <= 1
                    and row.get('opening_slot', 1) == 1 and not self.__dict__.get('precheck_done')):
                self.precheck_done = True  # one precheck (and at most one refund) per search
                problem = self.ale_precheck(lean.carry_cpp(reply['source']))
                row['precheck'] = dict(passed=problem is None, problem=(problem or '')[:400])
                if problem is not None:
                    self.first2_refused = reply['source'][:60000]
                    formal.TRIALS += 1  # no evaluation was used: the logical decision is refunded
                    row.update(outcome='REPLY_REJECTED', code='PRECHECK', error=problem[:400], trials=formal.TRIALS)
                    self.open_problem = ('PRECHECK: before its first evaluation your program was %s on the first %d DEV '
                                         'cases and failed. %s Nothing was evaluated; that decision was refunded (once per search). '
                                         'Fix the program and send it again.' % (lean.PRECHECK_VERB, lean.PRECHECK_CASES, problem))
                    self.save_open()
                    self._paid_admission_response = None
                    return self.reject_paid_admission(response, FormatRejection('PRECHECK', '$', problem[:300]))
            try:
                translated, record = lean.translate(reply, arm=arm, aliases=context['aliases'], shown=context['shown'],
                                                    programs=self.programs, root=self.config['initial_source_sha256'],
                                                    first=context['slot'] == 1)
                notes, changed = self.open_notes, []
                if arm in ('open_mech', 'open_mech_e', 'open_act', 'open_port') + lean.COLD_ARMS or arm in lean.MEMORY_ARMS:
                    notes, changed = lean.merge_notes(self.open_notes, record.pop('notes_update', None))
                if arm == 'open_space':
                    notes, changed = lean.merge_space(self.open_notes, record.pop('space_update', []))
                if arm in ('open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab'):
                    self.tool_pending = record.pop('analysis_raw', None)
                    self.tool_purpose = record.get('purpose')
                    record['analysis_requested'] = bool(self.tool_pending)
                if arm in ('open_proc', 'open_procd'):
                    notes = (self.open_notes + [dict(decision=context['slot'], mechanism=record['mechanism'],
                                                     prediction=record['prediction'], lesson=record['lesson'])])[-12:]
                    changed = ['ledger']
                if variant_of(self) in ('open_alemca', 'open_alemcs'):
                    self.alemca_pending = lean.clean_ale_tests(reply.get('test') if isinstance(reply, dict) else None,
                                                               switches_only=variant_of(self) == 'open_alemcs')
                    record['tests'] = list(self.alemca_pending)
                if variant_of(self) in ('open_labmca', 'open_labmcaq'):
                    names = self.config['task_contract'].get('variables', '')
                    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
                    self.mca_pending = lean.clean_tests(reply.get('test') if isinstance(reply, dict) else None, columns)
                    record['tests'] = list(self.mca_pending)
                if arm == 'open_mca':
                    names = self.config['task_contract'].get('variables', '')
                    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
                    self.mca_pending = lean.clean_tests(record.pop('tests_raw', None), columns)
                    record['tests'] = list(self.mca_pending)
                if arm == 'open_deep' and record.get('analysis'):
                    notes = (self.open_notes + [dict(decision=context['slot'], analysis=record['analysis'])])[-4:]
                    changed = ['analysis']
                if arm == 'open_ledger' and record.get('lesson') and self.observations:
                    on = context['aliases'][self.observations[-1]['program_id']]
                    notes = (self.open_notes + [dict(on=on, lesson=record['lesson'])])[-24:]
                    changed = [on]
            except lean.ReplyError as error:
                row.update(outcome='REPLY_REJECTED', code=error.code, error=str(error))
                self.open_problem = f'{error.code}: {error} Nothing was evaluated for that decision.'
                self.save_open()
                self._paid_admission_response = None
                return self.reject_paid_admission(response, FormatRejection(error.code, '$', str(error)))
            self.open_notes, self.open_show, self.open_problem = notes, record['show'], None
            row.update(record, outcome='TRANSLATED', notes_changed=changed, notes_after=len(notes))
            if translated['action'] == 'GENERATE_NEW':
                self.branch_slots[-1]['assigned_parent'] = translated['parent_ids'][0]
            if arm == 'open_deep' and translated.get('programs'):
                # A batch never exceeds the decision units or evaluations that remain.
                used = sum(entry['kind'] == 'EVALUATION' for entry in self.budget.entries)
                keep = max(1, min(len(translated['programs']), formal.TRIALS - (context['slot'] - 1),
                                  self.config['study_evaluation_limit'] - used))
                if keep < len(translated['programs']):
                    translated['programs'] = translated['programs'][:keep]
                    translated['execute_indices'] = list(range(keep))
                    row['batch_truncated'] = keep
            decision.clear()
            decision.update(translated)
            self.save_open()
            first = len(self.events)
            extra = len(translated.get('programs', [])) - 1
            if extra > 0:
                # Opening portfolio: the frozen slot rule admits one program per reply; this reply may
                # carry up to three, and each extra program uses one later decision.
                import branch_policy
                frozen_rule = branch_policy.slot_violation

                def portfolio_rule(d, parent, references):
                    if (d.get('action') == 'GENERATE_NEW' and d.get('parent_ids') == [parent]
                            and d.get('execute_indices') == list(range(len(d.get('programs', [])))) and len(d['programs']) <= 3):
                        return None
                    return frozen_rule(d, parent, references)
                formal.TRIALS -= extra
                row['portfolio_trials'] = formal.TRIALS
                with patch.object(branch_policy, 'slot_violation', portfolio_rule):
                    result = super().apply(decision)
            else:
                result = super().apply(decision)
            failure = next((e for e in self.events[first:] if e['event'] == 'DECISION_PROTOCOL_FAILURE'), None)
            if failure is not None:
                row['native_rejection'] = failure.get('error')
                self.open_problem = 'The system rejected your last reply: ' + str(failure.get('error'))[:300]
            self.save_open()
            return result

    class Archive(OpenApply, confirm.Audit, confirm.Branching, OpenProjection, native.long.Archive):
        pass

    class Plain(OpenApply, confirm.Audit, confirm.Branching, OpenProjection, native.long.Plain):
        pass

    original_load = research_runtime.load_file
    original_provider = research_runtime.provider_runtime

    def load_with_leases(path, name):
        module = original_load(path, name)
        if name == 'mechrsi_linux_owner':
            module.leases = native.validate_owner
        return module

    def provider_runtime(config):
        original_provider(config)
        import common_provider
        import httpx
        reported_identity = common_provider.reported_identity

        def exact_identity(response, model):
            value = reported_identity(response, model)
            served = set(filter(None, os.environ.get('MECH_OPEN_SERVED', '').split(','))) or {MODEL}
            if value['reported_model'] not in served or (response.get('reasoning') or {}).get('effort') != EFFORT:
                raise ValueError('Provider did not confirm ' + MODEL + ' ' + EFFORT)
            return value

        def factory(provider_config, *, transport=None):
            if transport is None:
                proxy = 'http://127.0.0.1:' + os.environ['CO_FORK_PROXY']
                transport = httpx.HTTPTransport(retries=0, proxy=proxy)
            return Rejected(provider_config, transport=transport)

        class Rejected(common_provider.CommonProvider):
            def __call__(self, credentials, operation, payload):
                import time
                for attempt in range(4):
                    result = super().__call__(credentials, operation, payload)
                    error = ((result.get('body') or {}).get('error') or {}) if isinstance(result.get('body'), dict) else {}
                    if result.get('status') != 400 or error.get('code') != 'request_rejected' or attempt == 3:
                        return result
                    time.sleep(4 * (attempt + 1))
                    payload = dict(payload, instructions=payload['instructions'] + '\n')

        common_provider.reported_identity = exact_identity
        common_provider.factory = factory

    os.environ.pop('RSI_RULE_MODE', None)
    research_runtime.load_file = load_with_leases
    research_runtime.provider_runtime = provider_runtime
    native.Budget.settle = native.settle
    formal.stock.model = confirm.stock
    formal.episode.ArchiveResearchLoop = Archive
    formal.episode.ResearchLoop = Plain
    formal.research.main(Path(__file__).resolve())


if __name__ == '__main__':
    main()
