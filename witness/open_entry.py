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
        return arm if arm in lean.ARMS else None

    class OpenProjection:
        """Placed after Branching in the MRO: wraps the native scoped request and replaces it."""

        def __init__(self, *args, **kwargs):
            self.open_notes, self.open_show, self.open_audit = [], [], []
            self.open_problem, self.open_context = None, None
            super().__init__(*args, **kwargs)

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
                                                                  with_history=arm == 'open_labh', with_probe=arm == 'open_labp',
                                                                  classification=arm == 'open_labml', ale=arm == 'open_alelab')
                if arm == 'open_diagx':
                    config['extrapolation_check'] = self.extrapolation_check(config)
                view, aliases, shown = lean.build_view(
                    arm=arm, config=config, observations=self.observations, programs=self.programs,
                    feedback=self.method_feedback or [], notes=self.open_notes, show=self.open_show,
                    decision_index=index, decisions_total=formal.TRIALS, evaluations_left=left,
                    last_parent=last_parent, last_problem=self.open_problem, minimize=self.config['minimize'])
                outgoing = dict(wire, instructions=lean.instructions(arm, self.config['task_contract']),
                                input=json.dumps(view, sort_keys=True, separators=(',', ':')))
                self.open_context = dict(aliases=aliases, shown=shown, slot=index)
                row = dict(slot=index, native_rule=slot['rule'], native_parent=slot['assigned_parent'],
                           native_payload=slot['logical_payload_sha256'], wire=digest(canonical(outgoing)),
                           shown=sorted(shown), evaluations_left=left, notes_before=len(self.open_notes),
                           hint=view.get('measured_line_hint'), observations_before=len(self.observations),
                           aliases=dict(aliases.by_alias))
                slot['logical_payload_sha256'] = row['wire']
                self.open_audit.append(row)
                self.save_open()
                return outgoing

            with patch.object(self.policy, 'payload', transform):
                return super().call_policy()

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
                    import ale_analysis
                    # The evaluator's own leaves (with OUTPUTS.json); 'evaluations' only keeps copies of the receipts.
                    leaves = sorted((self.output.parent / 'native-evaluations').glob('????-' + best['source_sha256'][:12]))
                    if not leaves:
                        raise ValueError('best program outputs unavailable')
                    cases = ale_analysis.cases_of(config['adapter_config']['data_path'], leaves[0], rows)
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
            if value['reported_model'] != MODEL or (response.get('reasoning') or {}).get('effort') != EFFORT:
                raise ValueError('Provider did not confirm ' + MODEL + ' ' + EFFORT)
            return value

        def factory(provider_config, *, transport=None):
            if transport is None:
                proxy = 'http://127.0.0.1:' + os.environ['CO_FORK_PROXY']
                transport = httpx.HTTPTransport(retries=0, proxy=proxy)
            return common_provider.CommonProvider(provider_config, transport=transport)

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
