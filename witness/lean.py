"""Witness author view (lean.py): one compact research state, free parent choice, local edits, optional notes.

Pure functions only. The runtime hook (open_entry.py) feeds the live native loop state in and
translates the author's reply back into one ordinary native generation (or abstention).
"""
import copy
import json
from pathlib import Path
import re

ARMS = ('open', 'open_mech', 'open_line', 'open_mem', 'open_xmem', 'open_best', 'open_lite', 'open_lite2', 'open_cold', 'open_cmem', 'open_cold_latest', 'open_cold2', 'open_cold3', 'open_mech_e', 'open_act', 'open_port', 'open_ledger', 'open_probe', 'open_deep', 'open_hmem', 'open_dmem', 'open_space', 'open_naive', 'open_diag', 'open_diag2', 'open_llmsr', 'open_mca', 'open_diagx', 'open_diags', 'open_diagi', 'open_proc', 'open_procd', 'open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab', 'open_alediag', 'open_labq', 'open_aleq', 'open_aleinst', 'open_labx', 'open_labnlh', 'open_aledelta', 'open_alestub', 'open_alemfirst', 'open_labmca', 'open_labparam', 'open_labnlhq', 'open_labmcaq', 'open_aleedit', 'open_aleautoinst', 'open_alemca', 'open_alemcs', 'open_alefirst', 'open_alefirst2', 'open_alefirst2e', 'open_alefirst3e', 'open_toolnl', 'open_procb', 'open_procw', 'open_labfix', 'open_naive40k', 'open_labnl40k')
BASE_ARM = {'open_toolnl': 'open_labnl', 'open_procb': 'open_naive', 'open_procw': 'open_labnl', 'open_labfix': 'open_labnl', 'open_naive40k': 'open_naive', 'open_labnl40k': 'open_labnl', 'open_alefirst3e': 'open_alelab', 'open_alefirst2e': 'open_alelab', 'open_alefirst2': 'open_alelab', 'open_alefirst': 'open_alelab', 'open_labmcaq': 'open_labnl', 'open_labparam': 'open_labnl', 'open_labnlhq': 'open_labnl', 'open_labmca': 'open_labnl', 'open_labx': 'open_labnl', 'open_labnlh': 'open_labnl', 'open_aledelta': 'open_alelab', 'open_alestub': 'open_alelab', 'open_alemfirst': 'open_alelab', 'open_labq': 'open_labnl', 'open_aleq': 'open_alelab', 'open_aleinst': 'open_alelab', 'open_alemcs': 'open_alelab', 'open_alemca': 'open_alelab', 'open_aleautoinst': 'open_alelab', 'open_aleedit': 'open_alelab'}
Q_ARMS = ('open_labq', 'open_aleq', 'open_alemfirst', 'open_labnlhq', 'open_labmcaq')
Q_PER_EVALUATION = 2
Q_TOTAL = 12
Q_TOTAL_BY = {'open_alemfirst': 24}
MEMORY_ARMS = ('open_mem', 'open_xmem', 'open_best', 'open_lite', 'open_lite2', 'open_hmem', 'open_dmem')
BEST_ARMS = ('open_best', 'open_lite', 'open_lite2')
LITE_ARMS = ('open_lite', 'open_lite2', 'open_cold', 'open_cmem', 'open_cold_latest', 'open_cold2', 'open_cold3')
COLD_ARMS = ('open_cold', 'open_cmem', 'open_cold_latest', 'open_cold2', 'open_cold3')
SAMPLE_ARMS = ('open_cold2', 'open_cold3')
CMEM_ARMS = ('open_cmem', 'open_cold3', 'open_mech_e')
SAMPLE = 3
MAX_NOTES = 8
NOTE_CHARS = 400
MAX_SHOWN = 5
TEXT = 360

BASE = '''You are the research author of an autonomous algorithm-discovery system.
Goal: deliver the algorithm with the best objective on a hidden test panel drawn like DEV.
The system delivers the earliest measured program with the best valid DEV objective after the
last decision, so every evaluation should be the most useful experiment you can run now.

Each reply is one decision. EVALUATE submits exactly one program; it is measured immediately on
the full DEV panel and consumes one evaluation and its CPU. ABSTAIN skips this decision's
evaluation (the decision is still used). Invalid programs, crashes and time-outs are recorded
as failed measurements and still consume the evaluation.

Build from any measured program: name it in "parent" by alias (P0 is the common root). Write
either "source" (a complete program; any redesign is allowed) or "edits": an ordered list of
{"find": exact text that occurs exactly once in the parent's current source, "replace": text},
applied to the parent's shown source. Edits are only possible for parents whose source is shown.
"show" (optional, up to 2 aliases) asks for those sources to be shown in your next decision.

The state lists every measurement with its parent, hypothesis, objective, per-case comparison
against its parent, and failures. "measured_line_hint" reports what the frozen MechRSI routing
rule would do (continue from the latest child when it changed outputs and improved its parent,
otherwise reopen from the root). It is information, not an instruction: continue, return to
any earlier program, combine ideas, or start a new direction as you judge best.
'''

FROZEN_PARAGRAPH = '"measured_line_hint" reports what the frozen MechRSI routing\nrule would do (continue from the latest child when it changed outputs and improved its parent,\notherwise reopen from the root). It is information, not an instruction: continue, return to\nany earlier program, combine ideas, or start a new direction as you judge best.'
LINE_PARAGRAPH = '"measured_line_hint" summarizes what the latest measurement\nestablished about its parent and where the current best program stands. A child that fails to\nimprove its parent tests only that specific change; it does not close the parent\'s line. It is\ninformation, not an instruction: continue, return to any earlier program, combine ideas, or\nstart a new direction as you judge best.'

NOTES = '''
Optional research notes persist across your decisions (at most 8, short). Use them for
cross-program questions about how the computation works, e.g. which component a gain depends
on, conditions under which a change helps or fails, or an alternative explanation not yet
excluded. Upsert by id: {"id":"N1","question":...,"claim":...,"status":"open|supported|
contradicted|revised|dropped","evidence":["P3","P5"],"next":...}. Measured facts come only from
the state; notes are your interpretations. A program can be useful even when its explanation
is contradicted, and a contradicted explanation does not make the program worthless. Writing
notes is never required and they must not stop you from trying a new idea.
'''

REPLY = '''
Return one JSON object only:
{"decision":"EVALUATE","parent":"P<k>","hypothesis":"what you change and why",
 "prediction":"expected effect on DEV","source":"<complete program>"  (or "edits":[...]),
 "show":["P<j>"]%s}
or {"decision":"ABSTAIN","reason":"..."%s}.
'''


MEMORY = '''
prior_mechanism_evidence lists the largest measured gains and losses from earlier independent
searches on %s (DEV only): each with its author's hypothesis, the exact code change against its
measured parent and the measured change normalized by that board's root objective (positive is
better). It is evidence from other instances and states, not a guarantee: adapt what fits your
parent, re-measure what you adopt, combine or go beyond it.
'''
MEMORY_FIELDS = '''each with its author's hypothesis, the exact code change against its
measured parent and the measured change'''
# Ablations of what the memory carries (the measured effect is always shown).
MEMORY_VARIANTS = {
    'open_hmem': ('''each with its author's hypothesis (the mechanism in words; the code is not
recorded) and the measured change''', ('parent_delta', 'hypothesis')),
    'open_dmem': ('''each with the exact code change against its measured parent (no explanation
is recorded) and the measured change''', ('parent_delta', 'code_change')),
}
LITE = '''
To keep requests short, the first decision shows the full evidence, best_known_program and the
DEV instances; later decisions show a compact evidence index (effect and hypothesis) and only the
sources of the current best and the latest program. Put "MEMORY" in "show" to see the
full evidence again next decision, or a program alias to see its source.
'''
COLD = '''
To keep requests short, the DEV instances are shown only in the first decision; later decisions
show the measurement table and only the source of the current best program. Put a program alias
in "show" to see its source in the next decision.
'''
CMEM = '''
in_search_mechanisms is built by the system from this search's own measurements: the changes
that most improved and most hurt their measured parents so far, each with its hypothesis, the
exact code change against that parent and the per-case outcome. Use it to see which mechanisms
helped or failed under which parent; it is evidence, not an instruction.
'''
PORT = '''
Opening portfolio: the first decision opens the search with three independent complete programs
built from P0, returned as "programs": [{"source": ..., "hypothesis": ..., "prediction": ...}, x3]
instead of a single "source". Make them three genuinely different designs (different construction
or search mechanisms), since most of the attainable gain on such tasks comes from the first strong
design. Each is measured on the full DEV panel and uses one evaluation; the two extra programs use
two later decisions, so the total of 12 evaluations is unchanged. Later decisions submit one
program as usual and may build on any of them.
'''
ACT = '''
Activation check: if a submitted program produces exactly the same DEV outputs as its measured
parent on every case, the change did not activate on DEV. Such a decision is refunded (at most 4
times per search): it still appears in the state as evidence, but does not use up one of your
decisions or evaluations. Prefer changes you expect to alter at least one DEV case.
'''
LEDGER = '''
mechanism_ledger is kept by the system from your own words and the measurements: for each recent
program, the change and why (its hypothesis), what you expected, what DEV measured against its
parent (objective change, which case indices got better or worse), an automatic check of your
expectation (confirmed, partly, refuted, not activated = identical DEV outputs, failed), and the
lesson you drew from it. Case indices refer to the DEV instances in order. Two fields are required
in every EVALUATE reply:
 "expect": {"objective": "better|same|worse", "cases": [indices of the DEV cases you expect this
   change to alter, if you can name them]}  -- a concrete, checkable expectation;
 "lesson": one sentence on what the latest measured program in the ledger shows about how the
   computation works and on which cases or conditions it holds or fails (cite ids like P4).
A refuted expectation tests an explanation, not the program's value: a program can be worth
keeping when its explanation fails, and a confirmed mechanism can still be worth combining or
generalizing. Use the ledger to choose the next experiment that best separates the explanations
still open; you may continue, return to any program, or redesign.
'''
PROBE = '''
Mechanism probes. A mechanism is one lever: one specific decision of the parent program that you
change, and why that should improve the objective. A new mechanism that is first measured inside
a large program with several untested parts rarely beats its parent and teaches nothing when it
fails; measured in its smallest form, its effect can be read and then extended.
The first decision opens the search with three probes built from P0, returned as
"programs": [{"mechanism": "short name", "hypothesis": ..., "prediction": ..., "source": ...}, x3]
instead of a single "source". Each probe isolates one different lever in the smallest complete
program that can show its effect: leave out estimators, statistics, safeguards and tuning that
the lever does not need. Make the three levers genuinely different (they change different
decisions of P0), not three versions of one idea. Each probe is measured on the full DEV panel
and uses one evaluation; the two extra probes use two later decisions, so the total of 12
evaluations is unchanged.
Later decisions submit one program and name its "mechanism" before the code: reuse a name from
mechanism_table when you extend, re-tune or combine measured mechanisms, and use a new name for a
new lever. Extend or combine what has a measured effect, one lever per step so that its effect can
be read. A new lever again starts as a smallest-form probe. One failed implementation does not
refute a mechanism; the table counts tries.
mechanism_table is kept by the system from the measurements: for each mechanism its programs,
tries, how many of them changed no DEV output, and its best program with the gain over P0.
"lines" in the measurements is the program size.
'''
DEEP_ONE = ('EVALUATE submits exactly one program; it is measured immediately on\n'
            'the full DEV panel and consumes one evaluation and its CPU.')
DEEP_BATCH = ('EVALUATE submits a batch of three programs built from one measured parent; each is\n'
              'measured on the full DEV panel and consumes one evaluation and its CPU.')
DEEP = '''
Deep decisions. This search has few decisions: 12 evaluations in 4 decisions of three programs
each. Spend each reply on reasoning before code. Every EVALUATE reply starts with "analysis",
written before any program:
 "evidence": what the measurements so far establish about how the computation works: which
   changes acted (changed DEV outputs), on which cases they helped or hurt, and what that rules in
   or out. In the first decision: what the DEV instances and P0's per-case results show about
   where objective is lost.
 "levers": the two to four candidate mechanisms you considered for this batch; for each, how often
   it would act on DEV and the expected sign and size of its effect.
 "plan": which three programs you submit and what the batch as a whole will tell you, for example
   three different levers, one lever at different strengths, or a combination next to its parts.
Then name one measured "parent" and give "programs": three objects
{"mechanism": "short name", "hypothesis": ..., "prediction": ..., "source": complete program}
(or "edits" against the parent's shown source instead of "source"). previous_analysis shows your
earlier analyses; mechanism_table aggregates the measurements by mechanism name (reuse a name when
you extend, re-tune or combine it). The sources of the best program and of the whole latest batch
are shown.
'''
DEEP_REPLY = '''
Return one JSON object only, fields in this order:
{"decision":"EVALUATE","analysis":{"evidence":"...","levers":"...","plan":"..."},"parent":"P<k>",
 "programs":[{"mechanism":"...","hypothesis":"...","prediction":"...","source":"<complete program>"},
             {...},{...}],
 "show":["P<j>"]}
or {"decision":"ABSTAIN","reason":"..."}.
'''
SPACE = '''
Mechanism space. Before writing any program, map the space of mechanisms for this task: the
distinct levers by which a program could beat P0. Your first reply starts with
"mechanism_space": four to six entries {"name": short name, "hypothesis": the lever and why it
should improve the objective, "expected": what DEV would show if it is right (which kinds of
cases move, roughly how much), "conditions": when it should help and when it should not}.
Make the entries genuinely different mechanisms, not versions of one idea.
The system keeps this map and shows it in every decision as mechanism_space, with the measured
status of each mechanism: its programs, tries, how many changed no DEV output, and its best
program with the gain over P0. Every EVALUATE reply names the "mechanism" its program tests,
before the code: one from the map, or a new name. "space_update" (optional) adds entries or
revises their text when the measurements teach you something about a mechanism.
The map is for choosing where the next evaluation is worth most: deepen a mechanism with
measured gain, retry one whose implementation did not act or was badly calibrated, combine
mechanisms, or test an untested one. One failed implementation does not refute a mechanism, and
nothing forces you to cover the map or to keep to it.
'''
SPACE_REPLY = '''
Return one JSON object only, fields in this order:
{"decision":"EVALUATE",
 "mechanism_space":[{"name":"...","hypothesis":"...","expected":"...","conditions":"..."}, ...]  (first reply),
 "space_update":[...]  (later replies, optional),
 "mechanism":"name of the mechanism this program tests","parent":"P<k>",
 "hypothesis":"what you change and why","prediction":"expected effect on DEV",
 "source":"<complete program>"  (or "edits":[...]),
 "show":["P<j>"]}
or {"decision":"ABSTAIN","reason":"..."}.
'''
BEST = '''best_known_program is the complete source with the largest verified DEV improvement over
the common root among those earlier searches (measured on another board). You may submit it
unchanged with parent P0 to start from it on this board, then research beyond it.
'''


NAIVE = '''You are improving a program for the task below.
Each reply submits one complete program. It is measured immediately on the full DEV panel and
uses one evaluation and its CPU. Invalid programs, crashes and time-outs are recorded as failed
and still use the evaluation. After the last evaluation the system delivers the earliest measured
program with the best valid DEV objective; it is then scored on a hidden test panel drawn like DEV.
The state lists every program measured so far with its DEV objective and shows the sources of the
root (P0), the best and the latest program.

Return one JSON object only: {"source":"<complete program>"}
'''


DIAG = '''
The state also has residual_diagnostics for the best program (and the latest, when different),
computed by the system from that program's fitted predictions on the DEV rows: residual = target -
prediction, in units of the target's standard deviation. For each input variable: the correlation
of the residual with the variable, the mean residual in six equal-count bins of the variable (a
systematic shape points to a missing or misspecified dependence), and the transforms and pairwise
products of the inputs whose correlation with the residual is largest (candidates for a missing term).
These are measurements, not instructions: the law you write is yours.
'''


def residual_diagnostics(config, observation, bins=6, top=3, shapes=False):
    """Where the fitted program still errs on the DEV rows, as numbers the author can reason about."""
    import numpy as np
    rows = (config.get('diag_predictions') or {}).get(observation.get('source_sha256')) or observation.get('raw_rows') or []
    if not observation.get('eligible_for_frontier') or not rows or 'predictions' not in rows[0]:
        return None
    cfg = config['adapter_config']
    pred = np.asarray([v for r in rows for v in r['predictions']], dtype=float)
    labels = np.asarray(json.loads(Path(cfg['labels']).read_bytes()), dtype=float)
    with np.load(cfg['input']) as d:
        X = np.asarray(d['X_eval'], dtype=float)
    if len(pred) != len(labels) or len(X) != len(labels):
        return None
    names = config['task_contract'].get('variables', '')
    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
    if len(columns) != X.shape[1]:
        columns = [f'x{i}' for i in range(X.shape[1])]
    scale = float(np.std(labels)) or 1.0
    r = (labels - pred) / scale

    def corr(a, b):
        sa, sb = np.std(a), np.std(b)
        return float(np.mean((a - a.mean()) * (b - b.mean())) / (sa * sb)) if sa > 0 and sb > 0 else 0.0

    per = {}
    candidates = []
    with np.errstate(all='ignore'):
        for j, name in enumerate(columns):
            v = X[:, j]
            edges = np.quantile(v, np.linspace(0, 1, bins + 1))
            idx = np.clip(np.searchsorted(edges, v, side='right') - 1, 0, bins - 1)
            profile = [[round(float(edges[k]), 4), round(float(edges[k + 1]), 4),
                        round(float(r[idx == k].mean()) if (idx == k).any() else 0.0, 4)] for k in range(bins)]
            per[name] = dict(corr=round(corr(r, v), 3), binned_mean_residual=profile)
            for label, f in ((f'{name}^2', v ** 2), (f'{name}^3', v ** 3), (f'|{name}|', np.abs(v)),
                             (f'log|{name}|', np.log(np.abs(v) + 1e-12)), (f'exp(-{name})', np.exp(-v)),
                             (f'sin({name})', np.sin(v)), (f'cos({name})', np.cos(v)), (f'1/{name}', 1 / v)):
                if np.isfinite(f).all():
                    candidates.append((label, corr(r, f)))
            for k in range(j + 1, len(columns)):
                candidates.append((f'{name}*{columns[k]}', corr(r, v * X[:, k])))
    candidates.sort(key=lambda c: -abs(c[1]))
    extra = dict(shape_fits=shape_fits(X, r, columns)) if shapes else {}
    return dict(**extra, nmse=round(float(np.mean((labels - pred) ** 2) / scale ** 2), 8),
                residual_rms_over_target_std=round(float(np.sqrt(np.mean(r ** 2))), 5),
                per_variable=per, top_correlated_terms=[[n, round(c, 3)] for n, c in candidates[:top]])


DIAG2 = '''
residual_diagnostics (computed by the system for the best program on the DEV rows): residual =
target - prediction in target standard deviations; per input, the mean residual in four equal-count
bins (bin edges given); and the input terms most correlated with the residual. Measurements only.
'''


def compact_diagnostics(config, observation):
    """Smaller residual diagnostics: four bins, two significant digits, the best program only."""
    full = residual_diagnostics(config, observation, bins=4, top=3)
    if full is None:
        return None
    sig = lambda v: float(f'{v:.2g}')
    return dict(per_input={name: dict(bin_edges=[sig(p[0]) for p in row['binned_mean_residual']] + [sig(row['binned_mean_residual'][-1][1])],
                                       mean_residual=[sig(p[2]) for p in row['binned_mean_residual']])
                           for name, row in full['per_variable'].items()},
                top_terms=[[n, sig(c)] for n, c in full['top_correlated_terms']])


LLMSR = '''You are a helpful assistant tasked with discovering mathematical function structures for
scientific systems. Complete the 'equation' function below, considering the physical meaning and
relationships of inputs.
The state shows earlier versions of the equation as equation_v0 and equation_v1, ordered from worse to
better on the fitting data. Write equation_v2, an improved version of equation_v1, as a complete
program that defines the function named equation (same arguments).

Return one JSON object only: {"source":"<complete program>"}
'''


def llmsr_view(config, observations, programs, aliases, obs_by_pid, valid, minimize, last_problem):
    """LLM-SR best-shot prompt at our budget: the two best measured programs, worse first, no scores."""
    ranked = sorted(valid, key=lambda o: (o['fitness'] if minimize else -o['fitness'], observations.index(o)))
    seen, top = set(), []
    for o in ranked:
        if o['program_id'] not in seen:
            seen.add(o['program_id'])
            top.append(o)
        if len(top) == 2:
            break
    top = top[::-1]
    contract = config['task_contract']
    view = {f'equation_v{k}': programs[o['program_id']]['source'] for k, o in enumerate(top)}
    view['task'] = {k: v for k, v in contract.items() if k in ('problem', 'variables', 'parameters', 'runtime', 'visibility')}
    if last_problem:
        view['problem_with_your_last_reply'] = last_problem
    best = top[-1]['program_id'] if top else config['initial_source_sha256']
    aliases.best = best
    aliases.invalid = {pid for pid, row in obs_by_pid.items() if not row.get('eligible_for_frontier')}
    return view, aliases, set()


MCA = '''
The system keeps a measured account of the mechanisms in your equations. A mechanism is one top-level
additive term of the expression that equation returns (to make mechanisms explicit, compute named
parts such as growth = ... and damping = ... and return their sum). For the best program the system
refits it without each mechanism in turn: mechanism_account.mechanisms gives nmse_without, the DEV
NMSE once that term is removed and the rest refit (close to the program's own nmse: the term carries
no weight; much larger: the fit depends on it). residual_diagnostics shows what the mechanisms leave
unexplained.
You may also name up to four candidate mechanisms in "test": Python expressions in the input
variables (NumPy as np, no params). Before your next decision the system adds each one, times one
fitted constant, to the best program and refits; mechanism_account.tests reports nmse_with. When the
program has no free constant left, the candidate replaces the mechanism with the least weight and the
program is refit (method "swap", naming the replaced term); if that frees no constant either, the
constant is fitted to the residual alone (method "residual").
Tests cost you no evaluation. These are measurements, not instructions: the law you write is yours.

Return one JSON object only: {"source":"<complete program>","test":["<expression>", ...]}
'''
MCA_TESTS = 4
MCA_SHOWN_TESTS = 8


def additive_terms(source):
    """(tree, holder, [(sign, node)]): top-level additive terms of what equation returns; a returned name
    assigned exactly once is expanded one level. Empty list when there is no single return."""
    import ast
    tree = ast.parse(source)
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'equation']
    if len(fns) != 1:
        return tree, None, []
    rets = [n for n in ast.walk(fns[0]) if isinstance(n, ast.Return)]
    if len(rets) != 1 or rets[0].value is None:
        return tree, None, []
    holder = rets[0]
    if isinstance(holder.value, ast.Name):
        assigns = [n for n in ast.walk(fns[0]) if isinstance(n, ast.Assign) and len(n.targets) == 1
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == holder.value.id]
        if len(assigns) == 1:
            holder = assigns[0]
    terms = []

    def flat(node, sign):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            flat(node.left, sign)
            flat(node.right, sign if isinstance(node.op, ast.Add) else -sign)
        else:
            terms.append((sign, node))
    flat(holder.value, 1)
    return tree, holder, terms


def mechanism_variants(source):
    """[(term text, program without that term)] for programs with at least two additive terms."""
    import ast
    try:
        _, _, terms = additive_terms(source)
    except SyntaxError:
        return []
    if len(terms) < 2:
        return []
    out = []
    for i, (sign, node) in enumerate(terms):
        tree, holder, again = additive_terms(source)
        rest = [(s, n) for k, (s, n) in enumerate(again) if k != i]
        expr = ' '.join(('+ ' if s > 0 else '- ') + '(' + ast.unparse(n) + ')' for s, n in rest)
        holder.value = ast.parse(expr[2:] if expr.startswith('+ ') else '0.0 ' + expr, mode='eval').body
        # Drop assignments the removed term alone used, so its constants become free for a swap test.
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'equation')
        changed = True
        while changed:
            changed = False
            for stmt in list(fn.body):
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    name = stmt.targets[0].id
                    if not any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) for n in ast.walk(fn)):
                        fn.body.remove(stmt)
                        changed = True
        text = ('- ' if sign < 0 else '') + ast.unparse(node)
        out.append((text if len(text) <= 90 else text[:87] + '...', ast.unparse(tree)))
    return out


def clean_tests(value, columns):
    """Candidate mechanism expressions from a reply: single Python expressions over the inputs and np."""
    import ast
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:MCA_TESTS]:
        if not isinstance(item, str) or not item.strip() or len(item) > 240:
            continue
        try:
            node = ast.parse(item.strip(), mode='eval')
        except SyntaxError:
            continue
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        if names <= set(columns) | {'np'} and not any(isinstance(n, (ast.Lambda, ast.NamedExpr)) for n in ast.walk(node)):
            out.append(item.strip())
    return out


def add_term(source, columns, expression):
    """The program plus the candidate times its lowest free constant; None when no constant is provably free."""
    args = ', '.join(columns)
    tail = source.split('def equation', 1)[-1].split(':', 1)[-1]
    used = {int(k) for k in re.findall(r'params\[(\d+)\]', source)}
    free = [k for k in range(10) if k not in used]
    if not free or re.search(r'params\[(?!\d+\])|\*params|params\.|params\s*[,)]', tail):
        return None
    return (source + f'\n\n_mechrsi_base_equation = equation\n\n\ndef equation({args}, params):\n'
            f'    import numpy as np\n    return _mechrsi_base_equation({args}, params) + params[{free[0]}] * ({expression})\n')


def residual_probe(columns, expression):
    """A program whose predictions are the candidate's values, for a one-constant fit to the residual."""
    return (f'import numpy as np\n\n\ndef equation({", ".join(columns)}, params):\n'
            f'    return np.broadcast_to(np.asarray({expression}, dtype=float), np.shape({columns[0]})) + 0.0 * params[0]\n')


DIAGX = '''
The state also has extrapolation_check for the best program: for each input variable the system
refit the program on the DEV rows outside that variable's lowest 15% (and, separately, its highest
15%) and measured the NMSE on the held-out rows (low_tail, high_tail; same scale as the program's own
nmse). A law that only interpolates fits the bulk but fails on held-out tails; a law that captures
the mechanism keeps a similar error there. Measurements only.
'''
TAIL_FRACTION = 0.15


def tail_panels(config, folder):
    """{'input:side': panel options}: fit rows = DEV rows outside one tail of one input, evaluation = that tail."""
    import hashlib
    import numpy as np
    cfg = config['adapter_config']
    with np.load(cfg['input']) as d:
        X, y = np.asarray(d['X_train'], float), np.asarray(d['y_train'], float)
    names = config['task_contract'].get('variables', '')
    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
    if len(columns) != X.shape[1]:
        columns = [f'x{i}' for i in range(X.shape[1])]
    scale = float(np.var(y)) or 1.0
    canon = lambda o: json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode() + b'\n'
    h = lambda raw: hashlib.sha256(raw).hexdigest()
    out = {}
    for j, name in enumerate(columns):
        lo, hi = np.quantile(X[:, j], [TAIL_FRACTION, 1 - TAIL_FRACTION])
        for side, mask in (('low_tail', X[:, j] <= lo), ('high_tail', X[:, j] >= hi)):
            if mask.all() or not mask.any():
                continue
            p = Path(folder) / f'{j}-{side}'
            if not (p / 'cases.json').exists():
                p.mkdir(parents=True, exist_ok=True)
                np.savez(p / 'input.npz', X_train=X[~mask], y_train=y[~mask], X_eval=X[mask], seed=np.int64(0))
                labels = [float(v) for v in y[mask]]
                (p / 'labels.json').write_bytes(canon(labels))
                (p / 'cases.json').write_bytes(canon([dict(case='tail', start=0, n=len(labels), scale=scale, labels=labels)]))
            out[f'{name}:{side}'] = dict(input=str(p / 'input.npz'), input_sha256=h((p / 'input.npz').read_bytes()),
                                            labels=str(p / 'labels.json'), labels_sha256=h((p / 'labels.json').read_bytes()),
                                            data_path=str(p / 'cases.json'), data_sha256=h((p / 'cases.json').read_bytes()))
    return out


DIAGS = '''
residual_diagnostics.shape_fits: for the best program the system also fitted, for each input v, a few
shape families to the residual by least squares (residual ~ a + b * shape(v), the shape's own
parameter chosen on a grid): power |v|^p, log(1 + c|v|), exp(-c v), v * exp(-c|v|), v / (1 + c|v|),
a sigmoid in v, and a sinusoid sin(w v + phase). explained is the share of the residual variance the
fit removes. A shape that explains much of the residual is a candidate for the missing dependence.
'''
SHAPE_TOP = 6


def shape_fits(X, r, columns, top=SHAPE_TOP):
    """Best one-parameter shape fits of residual r along each input (share of residual variance explained)."""
    import numpy as np
    total = float(np.var(r))
    if not total > 0:
        return []
    out = []

    def best_of(family, v, grid, make):
        best = None
        for g in grid:
            with np.errstate(all='ignore'):
                f = make(v, g)
            if not np.isfinite(f).all() or np.std(f) == 0:
                continue
            fc = f - f.mean()
            b = float(fc @ (r - r.mean()) / (fc @ fc))
            share = 1.0 - float(np.var(r - r.mean() - b * fc)) / total
            if best is None or share > best[0]:
                best = (share, g)
        return best

    for j, name in enumerate(columns):
        v = X[:, j]
        positive = bool((v > 0).all())
        scale = float(np.std(v)) or 1.0
        span = float(np.ptp(v)) or 1.0
        families = [
            ('|{v}|^p', np.round(np.arange(-2.0, 3.01, 0.1), 2), lambda x, p: np.abs(x) ** p if positive or p > 0 else np.full_like(x, np.nan)),
            ('log(1 + c*|{v}|)', np.logspace(-3, 2, 26) / scale, lambda x, c: np.log1p(c * np.abs(x))),
            ('exp(-c*{v})', np.concatenate([-np.logspace(-2, 1, 16), np.logspace(-2, 1, 16)]) / scale, lambda x, c: np.exp(-c * x)),
            ('{v}*exp(-c*|{v}|)', np.logspace(-2, 1, 16) / scale, lambda x, c: x * np.exp(-c * np.abs(x))),
            ('{v}/(1 + c*|{v}|)', np.logspace(-2, 2, 21) / scale, lambda x, c: x / (1 + c * np.abs(x))),
            ('sigmoid(({v} - c)/{s})', np.quantile(v, np.linspace(0.1, 0.9, 9)), lambda x, c: 1 / (1 + np.exp(-(x - c) / (0.1 * span)))),
        ]
        for label, grid, make in families:
            best = best_of(label, v, grid, make)
            if best is not None:
                out.append((best[0], label.format(v=name, s=f'{0.1 * span:.3g}').replace('{v}', name), best[1]))
        # Sinusoid: for each angular frequency, a and b of sin and cos are linear; phase follows from them.
        best = None

        def sinusoid(w):
            S = np.column_stack([np.sin(w * v), np.cos(w * v), np.ones_like(v)])
            coef, *_ = np.linalg.lstsq(S, r, rcond=None)
            return 1.0 - float(np.var(r - S @ coef)) / total, float(w), float(np.arctan2(coef[1], coef[0]))
        # At least two periods over the observed span (slower "sinusoids" are just smooth trends, which the
        # other families describe) and at most 200. Phase drift over the span makes frequency resolution
        # matter: a half-period grid, then a fine pass around the best.
        for periods in np.arange(2.0, 200.01, 0.5):
            row = sinusoid(periods * 2 * np.pi / span)
            if best is None or row[0] > best[0]:
                best = row
        centre = best[1] * span / (2 * np.pi)
        for periods in np.linspace(centre - 0.5, centre + 0.5, 41):
            row = sinusoid(periods * 2 * np.pi / span)
            if row[0] > best[0]:
                best = row
        if best is not None:
            out.append((best[0], f'sin(w*{name} + phase)', dict(w=best[1], phase=best[2])))
    out.sort(key=lambda row: -row[0])
    rows = []
    for share, label, param in out[:top]:
        if isinstance(param, dict):
            rows.append(dict(shape=label, w=float(f"{param['w']:.4g}"), phase=float(f"{param['phase']:.3g}"), explained=round(share, 3)))
        else:
            key = 'p' if label.startswith('|') else 'c'
            rows.append(dict(shape=label, **{key: float(f'{param:.4g}')}, explained=round(share, 3)))
    return rows


DIAGI = '''
The state also has data_geometry, measured by the system on the DEV rows: for each input u, how well
each other input and the target are determined by u alone (R^2 of a smooth one-variable fit along u;
1.0 means the rows lie on one curve in u). When the target and the other inputs are all determined by
u, the DEV rows cannot tell a dependence on u apart from a dependence on what u determines: a curve in
u fitted to DEV fits it exactly whether or not it is the law, and says nothing about rows off that
curve. Measurements only.
'''


def data_geometry(config):
    """R^2 of a 31-row moving average along each single input, for every other input and the target."""
    import numpy as np
    cfg = config['adapter_config']
    with np.load(cfg['input']) as d:
        X, y = np.asarray(d['X_train'], float), np.asarray(d['y_train'], float)
    names = config['task_contract'].get('variables', '')
    columns = [c.strip().split(':')[0] for c in names.split(';')] if names else []
    if len(columns) != X.shape[1]:
        columns = [f'x{i}' for i in range(X.shape[1])]

    def r2(u, w, k=15):
        order = np.argsort(u, kind='stable')
        ws = w[order]
        padded = np.pad(ws, (k, k), mode='edge')
        c = np.cumsum(np.insert(padded, 0, 0.0))
        smooth = (c[2 * k + 1:] - c[:-2 * k - 1]) / (2 * k + 1)
        v = float(np.var(ws))
        return round(1.0 - float(np.var(ws - smooth)) / v, 3) if v > 0 else None

    out = {}
    for i, u in enumerate(columns):
        row = {w: r2(X[:, i], X[:, j]) for j, w in enumerate(columns) if j != i}
        row['target'] = r2(X[:, i], y)
        out[f'given {u}'] = row
    return out


PROC = '''
Work as a mechanism-driven researcher. Each reply must first state:
- "mechanism": the mechanism (physical effect or structural idea) this program tests, in one sentence;
- "prediction": the DEV objective you expect for it, and why;
- "lesson": what the results so far taught you about the mechanisms already tried.
The state has research_ledger: every mechanism you tested, your prediction and the measured DEV
objective. Use it to decide what to test next: refine a mechanism that worked, drop one that failed,
and move to an untested mechanism when progress stalls.
'''
PROC_RETURN = 'Return one JSON object only: {"mechanism":"...","prediction":"...","lesson":"...","source":"<complete program>"}\n'


def research_ledger(notes, observations, aliases):
    rows = []
    for note in notes:
        k = note.get('decision')
        obs = observations[k] if isinstance(k, int) and k < len(observations) else None
        rows.append(dict(id=aliases[obs['program_id']] if obs else None, mechanism=note.get('mechanism'),
                         prediction=note.get('prediction'),
                         measured=(obs['fitness'] if obs.get('eligible_for_frontier') else 'failed') if obs else 'pending'))
    return rows


TOOL = '''
You may also include "analysis": the source of a Python function analyze(X, y, pred, names) using
NumPy and the Python standard library only. Before your next decision the system runs it in the
sandbox on the DEV rows: X is the input array (one column per input, in the order of names), y the
targets and pred the current best program's fitted DEV predictions. What it prints and what it
returns (as text) appear in the next state as analysis_output (the first 2000 characters). It costs
no evaluation (at most 20 CPU seconds). Use it to measure whatever would help you find the law.
'''
TOOL_RETURN = 'Return one JSON object only: {"source":"<complete program>","analysis":"<optional source of analyze>"}\n'


TOOLF = '''
You may also include "analysis": the source of a Python function analyze(X, y, pred, names, fit)
using NumPy, SciPy and the Python standard library. Before your next decision the system runs it in
the sandbox on the DEV rows: X is the input array (one column per input, in the order of names), y
the targets and pred the current best program's fitted DEV predictions. fit(equation) fits a
candidate equation(*inputs, params) exactly as a DEV evaluation does (BFGS from ten ones on these rows)
and returns (nmse, params): use it to test candidate laws before you submit one. What analyze prints
and returns (as text) appears in the next state as analysis_output (the first 2000 characters). It
costs no evaluation (at most 40 CPU seconds in all).
'''


TOOLH = '''
You may also include "analysis": the source of a Python function analyze(X, y, pred, names, history)
using NumPy and the Python standard library only. Before your next decision the system runs it in the
sandbox on the DEV rows: X is the input array (one column per input, in the order of names), y the
targets, pred the current best program's fitted DEV predictions, and history a dict mapping the id of
every program measured so far (P0, P1, ...) to its fitted DEV predictions. What it prints and what it
returns (as text) appear in the next state as analysis_output (the first 2000 characters). It costs
no evaluation (at most 20 CPU seconds). Use it to measure whatever would help you find the law.
'''


TOOLC = '''
Optional "analysis": source of analyze(X, y, pred, names) (NumPy, standard library). The system runs it
in the sandbox on the DEV rows (X inputs in the order of names, y targets, pred the best program's
fitted predictions) before your next decision and shows what it prints or returns as analysis_output
(first 1500 characters). No evaluation is used. Measure whatever helps you find the law.
'''


NOTEBOOK = '''
With an analysis you may add "purpose": one line saying what it checks. The state keeps
analysis_notebook: every earlier analysis with its purpose and the first 600 characters of its output
(the latest one is analysis_output, in full).
'''
NOTEBOOK_RETURN = 'Return one JSON object only: {"source":"<complete program>","analysis":"<optional source of analyze>","purpose":"<optional one line>"}\n'
NOTEBOOK_SHOWN = 6


def neutral_diag(text):
    for aside in ('(a systematic shape points to a missing or misspecified dependence)', '(candidates for a missing term)'):
        pattern = r'\s+' + r'\s+'.join(re.escape(w) for w in aside.split())
        text, n = re.subn(pattern, '', text)
        assert n == 1, aside
    return text


TOOLP = '''
You may also include "analysis": the source of a Python function analyze(X, y, pred, names, predict)
using NumPy and the Python standard library. Before your next decision the system runs it in the
sandbox on the DEV rows: X is the input array (one column per input, in the order of names), y the
targets and pred the current best program's fitted DEV predictions. predict(X_new) evaluates that best
program, fitted on these DEV rows exactly as an evaluation fits it, at any rows you construct (a 2-D
array, one column per input in the order of names): beyond the observed range, or at combinations of
inputs the DEV rows do not contain. What analyze prints and returns (as text) appears in the next
state as analysis_output (the first 2000 characters). It costs no evaluation (at most 40 CPU seconds).
'''


DIAGC = '''
The state also has dev_diagnostics for the best program, measured by the system on the DEV rows: the
confusion matrix (rows: true class, columns: predicted class), recall per class, and the input
columns whose standardized mean differs most between misclassified and correctly classified DEV rows.
These are measurements, not instructions.
'''
TOOLML = '''
You may also include "analysis": the source of a Python function analyze(X_train, y_train, X_dev,
y_dev, pred) using NumPy, SciPy, sklearn and the Python standard library. Before your next decision the
system runs it in the sandbox: X_train and y_train are the supplied training rows, X_dev and y_dev the
DEV rows and their labels, pred the current best program's DEV predictions. What it prints and returns
(as text) appears in the next state as analysis_output (the first 1500 characters). It costs no
evaluation (at most 40 CPU seconds).
'''


def class_predictions(config, rows):
    """DEV predictions in row order: the evaluator stores them per class case (rows of that label, in order)."""
    import numpy as np
    cfg = config['adapter_config']
    labels = np.asarray(json.loads(Path(cfg['labels']).read_bytes()))
    cases = json.loads(Path(cfg['data_path']).read_bytes())
    if not rows or len(rows) != len(cases) or 'predictions' not in rows[0]:
        return None, labels
    pred = np.full(len(labels), -1)
    for case, row in zip(cases, rows):
        idx = np.flatnonzero(labels == case['label'])
        if len(idx) != len(row['predictions']):
            return None, labels
        pred[idx] = row['predictions']
    return pred, labels


def class_diagnostics(config, observation, top=6):
    """Confusion matrix, per-class recall and error-associated columns of the best program on DEV."""
    import numpy as np
    rows = (config.get('diag_predictions') or {}).get(observation.get('source_sha256')) or observation.get('raw_rows') or []
    if not observation.get('eligible_for_frontier') or not rows or 'predictions' not in rows[0]:
        return None
    cfg = config['adapter_config']
    pred, labels = class_predictions(config, rows)
    if pred is None:
        return None
    with np.load(cfg['input']) as d:
        X = np.asarray(d['X_eval'], dtype=float)
    if len(pred) != len(labels) or len(X) != len(labels):
        return None
    classes = sorted(set(labels.tolist()) | set(pred.tolist()))
    index = {c: i for i, c in enumerate(classes)}
    cm = np.zeros((len(classes), len(classes)), dtype=int)
    for t, p in zip(labels, pred):
        cm[index[t], index[p]] += 1
    recall = {str(c): round(float(cm[i, i] / cm[i].sum()), 4) if cm[i].sum() else None for c, i in index.items()}
    wrong = pred != labels
    columns = []
    if wrong.any() and (~wrong).any():
        sd = X.std(axis=0)
        sd[sd == 0] = 1.0
        diff = (X[wrong].mean(axis=0) - X[~wrong].mean(axis=0)) / sd
        for j in np.argsort(-np.abs(diff))[:top]:
            columns.append([int(j), round(float(diff[j]), 3)])
    return dict(classes=[int(c) for c in classes], confusion=cm.tolist(), recall=recall,
                error_rate=round(float(wrong.mean()), 4), error_associated_columns=columns)


ALEDIAG = '''
The state also has case_diagnostics for the best program (and the latest, when different), measured
by the system on the DEV cases: for each case [index, first line of its input (the instance
parameters), judged score, seconds used, judge result when not accepted]; the judge's message for the
cases that were not accepted; the correlation of the score with each number on that first line; and,
for the best program, the end of the standard error recorded in each case as [case or cases, text] (a
program may report its own internal measurements there). These are measurements, not instructions.
'''
ALETOOL = '''
You may also include "analysis": the source of a Python function analyze(cases) using NumPy and the
Python standard library only. Before your next decision the system runs it in the sandbox on the DEV
cases of the current best program: cases is a list with one dict per DEV case holding "input" (the
full test-case file, including anything an interactive judge keeps hidden), "output" (what the program
wrote), "stderr", "score", "judge", "message" and "time". What it prints and what it returns (as text) appear in
the next state as analysis_output (the first 1500 characters). It costs no evaluation (at most 40 CPU
seconds). Use it to measure whatever would help you improve the program.
'''
CPP_TASK = False
NOT_COUNTED = 'a case was not accepted, so under the contest rule every case scores 0'


def is_ale(config):
    return (config.get('adapter_config') or {}).get('task') == 'ale'


def carry_cpp(source):
    """The C++ program as the Python string literal the native admission accepts (unwrapped by the evaluator)."""
    text = source.strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[1] if '\n' in text else ''
        text = text.rsplit('```', 1)[0]
    return 'CPP = ' + repr(text.strip() + '\n') + '\n'


def shown_source(config, source):
    if not is_ale(config):
        return source
    import ast
    try:
        value = ast.literal_eval(ast.parse(source).body[0].value)
        return value if isinstance(value, str) else source
    except (SyntaxError, ValueError, IndexError, AttributeError):
        return source


def ale_rows(config, observation):
    rows = (config.get('diag_predictions') or {}).get(observation.get('source_sha256')) or observation.get('raw_rows') or []
    return rows if rows and 'score' in rows[0] else None


def ale_mean(config, fitness):
    """Mean DEV score under the contest rule (maximize: the evaluator's cost is the deficit from a fixed cap;
    minimize: the cost is the score, with the cap for a case that is not accepted)."""
    cfg = config['adapter_config']
    return round(cfg['score_cap'] - fitness if cfg['maximize'] else fitness, 3)


def ale_entry(config, observation):
    entry = dict(mean_score=ale_mean(config, observation['fitness']))
    rows = ale_rows(config, observation)
    if rows:
        bad = {}
        for r in rows:
            if r['judge'] != 'ACCEPTED':
                bad[r['judge']] = bad.get(r['judge'], 0) + 1
        if bad:
            entry['not_accepted'] = bad
    return entry


def case_diagnostics(config, observation, stderr=False):
    """Per-case score, time and judge result of one measured program on DEV against the instance parameters."""
    import numpy as np
    rows = ale_rows(config, observation)
    if not observation.get('eligible_for_frontier') or not rows:
        return None
    scores = np.asarray([r['raw_score'] for r in rows], dtype=float)
    cases = [[k, r['header'], r['raw_score'], r['time']] + ([r['judge']] if r['judge'] != 'ACCEPTED' else [])
             for k, r in enumerate(rows)]
    numbers = []
    for r in rows:
        vals = []
        for t in r['header'].split():
            try:
                vals.append(float(t))
            except ValueError:
                vals.append(None)
        numbers.append(vals)
    corr = []
    for j in range(min(len(v) for v in numbers)):
        col = [v[j] for v in numbers]
        if None in col or len(set(col)) < 2 or scores.std() == 0:
            continue
        corr.append([j, round(float(np.corrcoef(np.asarray(col), scores)[0, 1]), 3)])
    out = dict(mean_score=ale_mean(config, observation['fitness']), mean_case_score=round(float(scores.mean()), 3),
               min_case_score=int(scores.min()), max_case_score=int(scores.max()),
               time_limit=config['adapter_config']['time_limit'], max_time=max(r['time'] for r in rows),
               cases=cases, score_vs_first_line_number=corr)
    if any(r['score'] != r['raw_score'] for r in rows):
        out['not_counted'] = NOT_COUNTED
    messages = {}
    for k, r in enumerate(rows):
        if r['judge'] != 'ACCEPTED':
            messages.setdefault((r['judge'], (r.get('message') or '').strip()[-160:]), []).append(k)
    if messages:  # the judge's reason for each case that was not accepted, identical ones listed once
        out['judge_messages'] = [[ks if len(ks) > 1 else ks[0], judge, text] for (judge, text), ks in messages.items()]
    if stderr:
        tails = {}
        for k, r in enumerate(rows):
            tail = (r.get('stderr') or '').strip()[-100:]
            if tail:
                tails.setdefault(tail, []).append(k)
        if tails:  # identical tails are listed once with the cases that share them
            out['stderr_end'] = [[ks if len(ks) > 1 else ks[0], tail] for tail, ks in tails.items()]
    return out


def naive_view(config, observations, programs, aliases, obs_by_pid, best, decision_index, decisions_total,
               evaluations_left, last_problem):
    """Plain score history for the naive author: no lineage, no per-case feedback, no hypotheses."""
    root = config['initial_source_sha256']
    latest = observations[-1] if observations else None
    shown = []
    for pid in [root] + ([best['program_id']] if best else []) + ([latest['program_id']] if latest else []):
        if pid not in shown and pid in obs_by_pid:
            shown.append(pid)
    scores = []
    for row in observations:
        entry = dict(id=aliases[row['program_id']])
        if row.get('eligible_for_frontier') and is_ale(config):
            entry.update(ale_entry(config, row))
        elif row.get('eligible_for_frontier'):
            entry['objective'] = row['fitness']
        else:
            entry['failed'] = clip(row.get('error') or 'invalid or incomplete measurement', 600 if is_ale(config) else 240)
        scores.append(entry)
    contract = config['task_contract']
    view = dict(
        budget=dict(evaluation=decision_index, of=decisions_total, evaluations_left_including_this=evaluations_left),
        best=(dict(id=aliases[best['program_id']], **({'mean_score': ale_mean(config, best['fitness'])} if is_ale(config) else
                                                         {'objective': best['fitness']})) if best else None),
        scores=scores,
        sources={aliases[pid]: shown_source(config, programs[pid]['source']) for pid in shown},
        task_rules=contract['common_research'],
    )
    if 'public_dev_cases' in contract:
        view['public_dev_cases'] = contract['public_dev_cases']
    else:
        view['task'] = {k: v for k, v in contract.items() if k not in ('interface', 'objective', 'common_research')}
    if last_problem:
        view['problem_with_your_last_reply'] = last_problem
    aliases.best = best['program_id'] if best else root
    aliases.invalid = {pid for pid, row in obs_by_pid.items() if not row.get('eligible_for_frontier')}
    return view, aliases, set(view['sources'])


QUICK = '''
An analysis can also be run on its own, before you commit an evaluation: reply
{"submit": false, "analysis": "<source of analyze>", "purpose": "<optional one line>"} with no source.
The system runs it at once and asks you again in the same step, with its output as analysis_output;
no evaluation is used. At most 2 analysis-only replies are allowed before each evaluation and 12 in the
whole search (budget.analysis_only_left_now and budget.analysis_only_left_in_search show what remains).
A reply with a source is evaluated as usual and may still carry an analysis, run before your next decision.
'''
QUICK_MCA = '''
Measurements can also be run on their own, before you commit an evaluation: reply
{"submit": false, "analysis": "<optional source of analyze>", "test": ["<optional expression>", ...],
"purpose": "<optional one line>"} with no source and at least one of analysis or test. The system runs them
at once and asks you again in the same step, with analysis_output and mechanism_account.tests updated; no
evaluation is used. At most 2 measurement-only replies are allowed before each evaluation and 12 in the whole
search (budget.analysis_only_left_now and budget.analysis_only_left_in_search show what remains). A reply with
a source is evaluated as usual and may still carry an analysis and tests, run before your next decision.
'''
INSTRUMENT = '''
You may instrument your program: write lines of the form "W key=value key2=value2" to standard error
(std::cerr) to record internal quantities you want to see (for example iterations completed, the final
temperature, the score reached by each phase, the time each phase used). The system parses these lines
on every DEV case: program_trace shows, for the best and the latest program, each key's last value per
case and how many times it was written. Keep standard error under 64 KB per case (anything beyond is
cut); writing costs run time, so record summaries rather than every iteration.
'''
ALETOOL_INST = '''
You may also include "analysis": the source of a Python function analyze(cases) using NumPy and the
Python standard library only. Before your next decision the system runs it in the sandbox on the DEV
cases of the current best program and, when different, of the latest program: cases is a list with one
dict per program and DEV case holding "program" ("best" or "latest"), "case" (the case index), "input"
(the full test-case file, including anything an interactive judge keeps hidden), "output" (what the
program wrote), "stderr" (up to its last 16000 characters), "trace" (key -> [last value, count] from its
W lines), "score", "judge", "message" and "time". What it prints and what it returns (as text) appear in
the next state as analysis_output (the first 1500 characters). It costs no evaluation (at most 40 CPU
seconds). Use it to measure whatever would help you improve the program.
'''


ALETOOL_BOTH = ALETOOL_INST.replace('"stderr" (up to its last 16000 characters), "trace" (key -> [last value, count] from its\nW lines), ', '"stderr", ')
CASE_CHANGE = '''
The state also has case_change: for the latest program, the change of each DEV case against the best
program (or, when the latest program is the new best, against the previous best): [case, score
change, judge result of the latest when not accepted], with how many cases got better, worse or
stayed the same. Measurements only.
'''
DEFAULT_ANALYZE = '''import numpy as np


def analyze(cases):
    s = np.array([c["score"] for c in cases], float)
    t = np.array([c["time"] for c in cases], float)
    out = ["n=%d score mean=%.1f min=%.0f max=%.0f; time mean=%.2f max=%.2f" % (len(s), s.mean(), s.min(), s.max(), t.mean(), t.max())]
    bad = [(i, c["judge"]) for i, c in enumerate(cases) if c["judge"] != "ACCEPTED"]
    if bad:
        out.append("not accepted: %s" % bad[:10])
    order = np.argsort(s)
    first = lambda c: c["input"].split("\\n", 1)[0][:40]
    out.append("worst (case, first line, score, time): %s" % [(int(i), first(cases[i]), int(s[i]), round(float(t[i]), 2)) for i in order[:6]])
    out.append("best (case, first line, score): %s" % [(int(i), first(cases[i]), int(s[i])) for i in order[-3:]])
    out.append("output lines per case: %s" % [c["output"].count("\\n") for c in cases][:32])
    return "\\n".join(out)
'''
STUB = '''
A default analysis is ready: reply "analysis": "default" to run it as is, or send your own version of
it (or any other analyze). Its source:
''' + DEFAULT_ANALYZE
MFIRST = '''
Every evaluation is preceded by one analysis step: when budget.phase is "analysis", reply
{"submit": false, "analysis": "<source of analyze>", "purpose": "<one line>"} with no source; the system runs it at
once and asks you again in the same step with its output as analysis_output. When budget.phase is "program",
submit your program as usual (one more analysis-only reply is allowed before it). No evaluation is used by
analysis steps.
'''


EDITS = '''
Instead of "source" you may send "edits": an ordered list of {"find": text that occurs exactly once in
the current best program's C++ source as shown in sources, "replace": its replacement}. The system
applies them in order to the best program and measures the result like any other program. Edits let
a program grow over the search without rewriting it; a complete "source" is still allowed at any time.
'''


AUTOINST = '''
Your program reports what it did through standard error: lines of the form "W key=value key2=value2"
(the system keeps the last 8000 characters of standard error per DEV case, so write summaries, at the
end of the run). Every program should keep a trace block like this one (adapt or extend the keys; drop
it only for a good reason):

  // trace: summary lines for program_trace
  static void trace_summary(long long iters, long long accepted, long long init_score, long long final_score,
                            double ms_init, double ms_total, int restarts) {
      std::cerr << "W iters=" << iters << " accepted=" << accepted << " restarts=" << restarts
                << " init=" << init_score << " final=" << final_score
                << " ms_init=" << ms_init << " ms_total=" << ms_total << "\\n";
  }

and call it once before exiting, with the main loop's iteration and acceptance counts, the score of
the initial and of the final solution as your program computes them, and the time used. The system
parses these lines on every DEV case: program_trace shows, for the best and the latest program, each
key's last value per case and how many times it was written.
'''

ALEMCA = """
The system keeps a measured account of the mechanisms in your program. A mechanism is a part of the
program behind a switch: declare it near the top as "#define MECH_<NAME> 1" (or "constexpr int MECH_<NAME> = 1;")
and guard that part with it, e.g. "if (MECH_<NAME>) { ... }". For the best program the system rebuilds it
with each switch set to 0 in turn (the first 4 declared) and judges it on the DEV cases:
mechanism_account.mechanisms gives mean_score_without (the program's own is mechanism_account.mean_score)
and on how many cases the score got better, worse or stayed the same without it (about the same: the part
carries no weight; much worse: the score depends on it).
You may also name up to 2 settings in "test": objects that map numeric constants of the best program
(#define, constexpr or const) to new values, for example {"MECH_KICK": 0, "TEMP0": 2.5}. Before your next
decision the system rebuilds the best program with those values and judges it on the DEV cases;
mechanism_account.tests reports mean_score_with and the per-case change. Switch-offs and tests cost you no
evaluation. These are measurements, not instructions: the program you write is yours.
"""
ALEMCS = ALEMCA.replace("""You may also name up to 2 settings in "test": objects that map numeric constants of the best program
(#define, constexpr or const) to new values, for example {"MECH_KICK": 0, "TEMP0": 2.5}. Before your next
decision the system rebuilds the best program with those values and judges it on the DEV cases;""", """You may also name up to 2 settings in "test": objects that set mechanism switches of the best program to
0 or 1, alone or together, for example {"MECH_KICK": 0, "MECH_SWEEP": 0}. Before your next decision the
system rebuilds the best program with those switches and judges it on the DEV cases;""")
assert ALEMCS != ALEMCA
ALEMCA_MECHS = 4
ALEMCA_TESTS = 2
ALEMCA_SHOWN = 6
KNOB = re.compile(
    r'(?:^|(?<=[;{}]))([ \t]*(?:#[ \t]*define[ \t]+([A-Za-z_]\w*)[ \t]+'
    r'|(?:static[ \t]+)?(?:inline[ \t]+)?(?:constexpr|const)[ \t]+(?:unsigned[ \t]+|signed[ \t]+)?'
    r'(?:long long|long double|int|long|short|double|float|bool|size_t|int64_t|int32_t|uint64_t|uint32_t|ll|ull|ld)'
    r'[ \t]+([A-Za-z_]\w*)[ \t]*=[ \t]*))'
    r'(-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?:[uUlLfF]{0,3})|true|false)(?=[ \t]*(?:[;,]|//|/\*|$))', re.M)


def cpp_knobs(cpp):
    """Numeric constants of a C++ program: [(name, value text)] in order, first definition of each name."""
    seen, out = set(), []
    for m in KNOB.finditer(cpp):
        name = m.group(2) or m.group(3)
        if name not in seen:
            seen.add(name)
            out.append((name, m.group(4)))
    return out


def mech_switches(cpp):
    return [(n, v) for n, v in cpp_knobs(cpp) if n.startswith('MECH_') and v.rstrip('uUlLfF') not in ('0', '0.0', 'false')]


def set_knobs(cpp, values):
    """The program with the named numeric constants set to new values; None if a name is not one of them."""
    known = dict(cpp_knobs(cpp))
    if not values or not set(values) <= set(known):
        return None

    def text(name, v):
        if known[name] in ('true', 'false'):
            return 'true' if v else 'false'
        v = float(v)
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)

    def sub(m):
        name = m.group(2) or m.group(3)
        return m.group(1) + text(name, values[name]) if name in values else m.group(0)
    return KNOB.sub(sub, cpp)


def clean_ale_tests(value, switches_only=False):
    """Author settings from a reply: up to ALEMCA_TESTS objects of up to 8 identifier -> finite number."""
    import math
    out = []
    if not isinstance(value, list):
        return out
    for item in value[:ALEMCA_TESTS]:
        if (isinstance(item, dict) and 0 < len(item) <= 8
                and all(isinstance(k, str) and re.fullmatch(r'[A-Za-z_]\w*', k) and isinstance(v, (int, float))
                        and math.isfinite(float(v)) for k, v in item.items())
                and (not switches_only or all(k.startswith('MECH_') and float(v) in (0.0, 1.0) for k, v in item.items()))):
            out.append({k: (int(v) if isinstance(v, bool) else v) for k, v in item.items()})
    return out


ALEFIRST = '''
This is a heuristic optimisation contest: the problems are typically NP-hard and solution quality is what
scores. Write every program as a strong contest submission. In particular the first program you build from
P0 should already be a complete, competitive solution, not a minimal baseline: a valid constructive solution
first, then an improvement phase that fits the problem (for example local search, simulated annealing or beam
search) with fast incremental evaluation of each change, that keeps the best valid answer and uses most of the
safe time budget. Later decisions then refine a strong program instead of rebuilding a weak one. Before your
first program is evaluated the system compiles it and runs it on the first 4 DEV cases; if it does not
compile, crashes, exceeds the time limit or is not accepted by the judge, it comes back to you with the
compiler or judge messages (no scores) and that decision is refunded, once per search.
'''
PRECHECK_CASES = 4
PRECHECK_VERB = 'compiled and run'


FIRST2 = """You are a world-class algorithm engineer, and you are very good at programming. You are participating
in a heuristic programming contest: the problem (in the state, under "task") is typically NP-hard, and what scores
is the quality of the answer your program finds within the time limit.

The state is JSON: the task, the starting program P0 (a placeholder) with its measurements on the DEV cases, and the
budget of the search. This step writes the first real program of the search. Make it a strong, complete contest
submission, not a minimal baseline: analyse the problem and its scoring, then design the approach - typically a good
constructive solution followed by an improvement phase that fits the problem (for example local search, simulated
annealing or beam search) with fast incremental evaluation of each change - keep the best valid answer, and use most
of the time limit while leaving a safety margin (the program measures its own elapsed time). Be thoughtful: explain
your reasoning thoroughly before the code. Later decisions will refine this program, so build it to be improved.

Before it is evaluated the system compiles it and runs it on the first 4 DEV cases; if it does not compile, crashes,
exceeds the time limit or is not accepted by the judge, it comes back to you (as your_refused_first_program, with the
compiler or judge messages, no scores) and that decision is refunded, once per search.

Reply format for this step only: your explanation, then the complete C++ program in one ```cpp code block (the last
```cpp block of the reply is taken). No JSON is needed for this reply; the following steps use the search's own JSON
reply format.
"""


def first2_instructions(contract):
    return FIRST2 + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n'


def last_cpp_block(text):
    """The last fenced program block of a free-text reply (C++ with main(), or Python on AlgoTune boards), else None."""
    if not isinstance(text, str):
        return None
    if PYTHON_PROGRAMS:
        blocks = [b for b in re.findall(r'```[ \t]*(?:python|py|Python|python3)?[ \t]*\n(.*?)```', text, re.S) if b.strip()]
    else:
        blocks = [b for b in re.findall(r'```[ \t]*(?:cpp|c\+\+|C\+\+|cc|cxx)?[ \t]*\n(.*?)```', text, re.S) if 'main' in b]
    return blocks[-1] if blocks else None


def variant_instructions(arm, contract):
    base = BASE_ARM[arm]
    text = instructions(base, contract)
    head, tail = text.split('\nTask interface: ', 1)
    if arm in Q_ARMS:
        head = head.replace(NOTEBOOK_RETURN, QUICK + '\n' + NOTEBOOK_RETURN
                            + 'or, for an analysis-only reply: {"submit":false,"analysis":"<source of analyze>","purpose":"<optional one line>"}\n')
    if arm == 'open_aleinst':
        assert ALETOOL in head
        head = head.replace(ALETOOL, INSTRUMENT + ALETOOL_INST)
    if arm in ('open_alemca', 'open_alemcs'):
        assert ALETOOL in head and NOTEBOOK_RETURN in head
        head = head.replace(ALETOOL, ALETOOL + (ALEMCS if arm == 'open_alemcs' else ALEMCA)).replace(NOTEBOOK_RETURN, NOTEBOOK_RETURN.replace(
            '"purpose":"<optional one line>"}', '"purpose":"<optional one line>","test":[{"<NAME>": <number>, ...}, ...]}'))
    if arm == 'open_aleautoinst':
        assert ALETOOL in head
        head = head.replace(ALETOOL, AUTOINST + ALETOOL_INST.replace('(up to its last 16000 characters)', '(its last 8000 characters)'))
    if arm == 'open_aledelta':
        assert ALETOOL in head and ALETOOL_BOTH != ALETOOL_INST
        head = head.replace(ALETOOL, CASE_CHANGE + ALETOOL_BOTH)
    if arm == 'open_alestub':
        assert ALETOOL in head
        head = head.replace(ALETOOL, ALETOOL + STUB)
    if arm == 'open_alemfirst':
        head = head.replace(QUICK, MFIRST)
    if arm in ('open_labmca', 'open_labmcaq'):
        body = MCA.rsplit('\nReturn one JSON object only', 1)[0] + '\n'
        assert DIAG in head and NOTEBOOK_RETURN in head
        head = head.replace(DIAG, DIAG + body).replace(
            NOTEBOOK_RETURN, NOTEBOOK_RETURN.replace('"purpose":"<optional one line>"}', '"purpose":"<optional one line>","test":["<optional expression>", ...]}'))
    if arm == 'open_labmcaq':
        assert head.count(QUICK) == 1 and head.count('or, for an analysis-only reply: {"submit":false,"analysis":"<source of analyze>","purpose":"<optional one line>"}') == 1
        head = head.replace(QUICK, QUICK_MCA).replace('or, for an analysis-only reply: {"submit":false,"analysis":"<source of analyze>","purpose":"<optional one line>"}', 'or, for a measurement-only reply: {"submit":false,"analysis":"<optional source of analyze>","test":["<optional expression>", ...],"purpose":"<optional one line>"}')
    if arm in ('open_aleedit', 'open_alefirst2e', 'open_alefirst3e'):
        assert NOTEBOOK_RETURN in head
        head = head.replace(NOTEBOOK_RETURN, EDITS + '\n' + NOTEBOOK_RETURN.replace(
            '{"source":"<complete program>"', '{"source":"<complete program>" (or "edits":[{"find":"...","replace":"..."}, ...])'))
    if arm in ('open_alefirst', 'open_alefirst2', 'open_alefirst2e', 'open_alefirst3e'):
        assert ALEDIAG in head
        head = head.replace(ALEDIAG, ALEFIRST + ALEDIAG)
    if arm == 'open_labx':
        assert DIAG in head
        head = head.replace(DIAG, DIAG + DIAGX)
    if arm == 'open_labnlh':
        assert TOOL in head
        head = head.replace(TOOL, TOOLH)
    head = controlled_instructions(arm, head)
    return head + '\nTask interface: ' + tail


def case_change(config, latest, reference):
    """Per-case score and judge change of the latest program against a reference program on DEV."""
    a, b = ale_rows(config, latest), ale_rows(config, reference)
    if not a or not b or len(a) != len(b):
        return None
    rows, up, down = [], 0, 0
    for k, (x, y) in enumerate(zip(a, b)):
        diff = x['raw_score'] - y['raw_score']
        up, down = up + (diff > 0), down + (diff < 0)
        rows.append([k, diff] + ([x['judge']] if x['judge'] != 'ACCEPTED' else []))
    return dict(better=up, worse=down, same=len(rows) - up - down, cases=rows)


def parse_trace(stderr, keys=12, chars=24):
    """W key=value lines of one case's standard error -> {key: [last value, count]} (first `keys` keys)."""
    trace = {}
    for line in (stderr or '').splitlines():
        if not line.startswith('W '):
            continue
        for token in line[2:].split():
            if '=' not in token:
                continue
            k, v = token.split('=', 1)
            k = k[:32]
            if k not in trace:
                if len(trace) >= keys:
                    continue
                trace[k] = [None, 0]
            trace[k][0] = v[:chars]
            trace[k][1] += 1
    return trace


def trace_summary(traces):
    """Per-case traces of one program -> compact table: keys, per case [index, last values...], mean counts."""
    keys = []
    for t in traces:
        for k in t:
            if k not in keys and len(keys) < 12:
                keys.append(k)
    if not keys:
        return None
    rows = [[i] + [(t.get(k) or [None])[0] for k in keys] for i, t in enumerate(traces)]
    counts = {k: round(sum((t.get(k) or [None, 0])[1] for t in traces) / len(traces), 1) for k in keys}
    return dict(keys=keys, cases=rows, mean_writes_per_case=counts)


def instructions(arm, contract):
    if arm in BASE_ARM:
        return variant_instructions(arm, contract)
    if arm == 'open_llmsr':
        return LLMSR + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n'
    if arm == 'open_labp':
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + DIAG + TOOLP + '\n' + TOOL_RETURN
                + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm == 'open_labml':
        notebook = NOTEBOOK.replace('first 600 characters', 'first 300 characters')
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + DIAGC + TOOLML + notebook + '\n' + NOTEBOOK_RETURN
                + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm == 'open_alediag':
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + ALEDIAG + '\n'
                + 'Return one JSON object only: {"source":"<complete program>"}\n'
                + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm == 'open_alelab':
        notebook = NOTEBOOK.replace('first 600 characters', 'first 300 characters')
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + ALEDIAG + ALETOOL + notebook + '\n' + NOTEBOOK_RETURN
                + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm in ('open_labn', 'open_labw', 'open_labnl'):
        head = NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n'
        diag = neutral_diag(DIAG) if arm == 'open_labw' else DIAG
        notebook = NOTEBOOK.replace('first 600 characters', 'first 300 characters') if arm == 'open_labnl' else NOTEBOOK
        tail = (notebook + '\n' + NOTEBOOK_RETURN) if arm != 'open_labw' else ('\n' + TOOL_RETURN)
        return head + diag + TOOL + tail + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n'
    if arm == 'open_labc':
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + DIAG2 + TOOLC + '\n' + TOOL_RETURN
                + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm in ('open_tool', 'open_labd', 'open_labf', 'open_labh'):
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + (DIAG if arm != 'open_tool' else '')
                + {'open_labf': TOOLF, 'open_labh': TOOLH}.get(arm, TOOL) + '\n' + TOOL_RETURN + '\nTask interface: '
                + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm in ('open_proc', 'open_procd'):
        head = NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n'
        return (head + (DIAG if arm == 'open_procd' else '') + PROC + '\n' + PROC_RETURN + '\nTask interface: '
                + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm == 'open_mca':
        assert NAIVE.endswith('Return one JSON object only: {"source":"<complete program>"}\n')
        return (NAIVE.rsplit('\nReturn one JSON object only', 1)[0] + '\n' + DIAG + MCA + '\nTask interface: '
                + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n')
    if arm in ('open_naive', 'open_diag', 'open_diag2', 'open_diagx', 'open_diags', 'open_diagi'):
        return NAIVE + {'open_diag': DIAG, 'open_diag2': DIAG2, 'open_diagx': DIAG + DIAGX, 'open_diags': DIAG + DIAGS,
                        'open_diagi': DIAG + DIAGI}.get(arm, '') + '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n'
    base = BASE.replace(FROZEN_PARAGRAPH, LINE_PARAGRAPH) if arm == 'open_line' else BASE
    mech = arm in ('open_mech', 'open_mech_e', 'open_act', 'open_port') + COLD_ARMS or arm in MEMORY_ARMS
    text = base + (NOTES if mech else '')
    if arm == 'open_deep':
        assert DEEP_ONE in text
        text = text.replace(DEEP_ONE, DEEP_BATCH) + DEEP
    if arm in MEMORY_ARMS:
        memory_text = MEMORY % ('other boards of this task' if arm != 'open_xmem' else 'the other two combinatorial tasks (different problems, same kind of solver research)')
        if arm in MEMORY_VARIANTS:
            assert MEMORY_FIELDS in memory_text
            memory_text = memory_text.replace(MEMORY_FIELDS, MEMORY_VARIANTS[arm][0])
        text += memory_text
    if arm in BEST_ARMS:
        text += BEST
    if arm == 'open_lite':
        text += LITE
    if arm in COLD_ARMS:
        text += (COLD.replace('only the source of the current best program', 'the sources of the current best and the latest program')
                 if arm == 'open_cold_latest' else
                 COLD.replace('the DEV instances are shown only in the first decision',
                              'all DEV instances are shown in the first decision and a sample of three in later ones')
                 if arm in SAMPLE_ARMS else COLD)
    if arm in CMEM_ARMS:
        text += CMEM
    if arm == 'open_act':
        text += ACT
    if arm == 'open_port':
        text += PORT
    if arm == 'open_ledger':
        text += LEDGER
    if arm == 'open_probe':
        text += PROBE
    if arm == 'open_space':
        text += SPACE
    if arm == 'open_cold3':
        text += ('\nmax_case_seconds is the slowest single DEV case of each measured program; '
                 'per-case time caps apply to every hidden case too.\n')
    if arm == 'open_lite2':
        text += LITE.replace('sources of the current best and the latest program', 'source of the current best program')
    extra = ',\n "notes":[...]' if mech else ''
    if arm == 'open_ledger':
        extra = ',\n "expect":{"objective":"better","cases":[...]},"lesson":"..."'
    reply = REPLY
    if arm == 'open_probe':
        reply = reply.replace('"hypothesis":"what you change and why"',
                              '"mechanism":"short name of the lever","hypothesis":"what you change and why"')
    text += (DEEP_REPLY if arm == 'open_deep' else SPACE_REPLY if arm == 'open_space'
             else reply % (extra, ',"notes":[...]' if mech else ''))
    text += '\nTask interface: ' + contract['interface'] + '\nObjective: ' + contract['objective'] + '\n'
    return text


def clip(value, n=TEXT):
    if value is None:
        return None
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True)
    return value if len(value) <= n else value[:n - 3] + '...'


class Aliases:
    """Stable short names P0, P1, ... in measurement order; P0 is the root."""

    def __init__(self, observations, root):
        self.by_pid, self.by_alias = {}, {}
        self.add(root)
        for row in observations:
            self.add(row['program_id'])

    def add(self, pid):
        if pid not in self.by_pid:
            alias = f'P{len(self.by_pid)}'
            self.by_pid[pid], self.by_alias[alias] = alias, pid

    def __getitem__(self, pid):
        return self.by_pid[pid]


def costs(row):
    return [r['cost'] for r in row.get('raw_rows') or []]


def compare(child, parent, minimize):
    a, b = costs(child), costs(parent)
    if not a or len(a) != len(b):
        return None
    sign = 1 if minimize else -1
    better = sum(sign * (x - y) < 0 for x, y in zip(a, b))
    worse = sum(sign * (x - y) > 0 for x, y in zip(a, b))
    return dict(better=better, worse=worse, same=len(a) - better - worse)


def hint(observations, programs, feedback, last_parent, root, aliases):
    """Mirror the frozen next_route() outcome for the latest slot, as text."""
    if not observations or len(observations) == 1:
        return 'No author measurement yet: the frozen rule would open from the root.'
    latest = observations[-1]
    pair = feedback[-1] if feedback else None
    name = aliases[latest['program_id']]
    if not pair or pair['observation_id'] != latest['observation_id']:
        return f'{name} has no complete paired measurement: the frozen rule would reopen from the root.'
    if last_parent is not None and pair['parent_sha256'] != last_parent:
        return f'{name} was not built from its declared parent: the frozen rule would reopen from the root.'
    parent = aliases[pair['parent_sha256']]
    changed = len(pair['changed_case_indices'])
    gain = sum(pair['paired_improvement_by_case'])
    if not changed:
        return f'{name} produced the same DEV outputs as {parent}: the frozen rule would reopen from the root.'
    if gain <= 0:
        return (f'{name} changed {changed} case outputs but did not improve {parent} '
                f'(paired gain {gain:g}): the frozen rule would reopen from the root.')
    return (f'{name} changed {changed} case outputs and improved {parent} (paired gain {gain:g}): '
            f'the frozen rule would continue from {name}.')


def line_hint(observations, programs, feedback, aliases, minimize=True):
    """Facts about the latest parent/child pair and the incumbent, without a routing verdict."""
    valid = [o for o in observations if o.get('eligible_for_frontier')]
    if len(observations) <= 1 or not valid:
        return 'Only the root is measured.'
    best = min(valid, key=lambda o: o['fitness'] if minimize else -o['fitness'])
    first = next(o for o in valid if o['fitness'] == best['fitness'])
    latest = observations[-1]
    name = aliases[latest['program_id']]
    parents = programs[latest['program_id']].get('occurrences', [{}])[0].get('parents') or []
    parent = aliases[parents[0]] if parents and parents[0] in aliases.by_pid else None
    pair = feedback[-1] if feedback and feedback[-1]['observation_id'] == latest['observation_id'] else None
    if not latest.get('eligible_for_frontier'):
        head = f'Latest {name} (from {parent}) failed its measurement.'
    elif pair is None:
        head = f'Latest {name} (from {parent}) has no paired comparison with its parent.'
    else:
        gain = sum(pair['paired_improvement_by_case'])
        changed = len(pair['changed_case_indices'])
        verdict = 'improved' if changed and gain > 0 else 'did not improve'
        head = (f'Latest {name} (from {parent}) changed {changed} case outputs and {verdict} its parent '
                f'(paired gain {gain:g}).')
    incumbent = aliases[first['program_id']]
    since = len(observations) - 1 - observations.index(first)
    tail = (f' Current best: {incumbent} (objective {first["fitness"]:g}), '
            f'{since} later measurement(s) have not beaten it.')
    return head + tail


def in_search_record(observations, programs, aliases, minimize=True, gains=3, losses=2, lines=24):
    """Largest measured gains and losses against measured parents within this search."""
    import difflib
    by_pid = {}
    for o in observations:
        by_pid.setdefault(o['program_id'], o)
    rows = []
    for o in observations[1:]:
        program = programs[o['program_id']]
        parents = program.get('occurrences', [{}])[0].get('parents') or []
        if not parents or parents[0] not in by_pid:
            continue
        parent = by_pid[parents[0]]
        if not (o.get('eligible_for_frontier') and parent.get('eligible_for_frontier')):
            continue
        sign = 1 if minimize else -1
        gain = sign * (parent['fitness'] - o['fitness'])
        diff = list(difflib.unified_diff(programs[parent['program_id']]['source'].splitlines(),
                                         program['source'].splitlines(), lineterm='', n=1))[2:]
        if len(diff) > lines:
            diff = diff[:lines] + [f'... [{len(diff) - lines} more diff lines]']
        rows.append(dict(id=aliases[o['program_id']], parent=aliases[parents[0]], gain=gain,
                         cases_vs_parent=compare(o, parent, minimize), hypothesis=clip(program.get('hypothesis'), 200),
                         code_change='\n'.join(diff)))
    best = sorted((r for r in rows if r['gain'] > 0), key=lambda r: -r['gain'])[:gains]
    worst = sorted((r for r in rows if r['gain'] < 0), key=lambda r: r['gain'])[:losses]
    return dict(largest_gains=best, largest_losses=worst, measured_changes=len(rows))


BATCH = 3
MECH = re.compile(r'^\[mech: ([^\]]{1,80})\] ?')


def code_lines(source):
    return sum(1 for line in source.splitlines() if line.strip() and not line.strip().startswith('#'))


def mechanism_of(program):
    m = MECH.match(program.get('hypothesis') or '')
    return m.group(1).strip() if m else 'unnamed'


def mechanism_table(observations, programs, feedback, aliases, minimize=True):
    """Per-mechanism aggregate of this search's measurements (the unit of credit is the mechanism)."""
    if len(observations) <= 1:
        return []
    root = observations[0]
    sign = 1 if minimize else -1
    table, seen = {}, set()
    for o in observations[1:]:
        pid = o['program_id']
        if pid in seen:
            continue
        seen.add(pid)
        name = mechanism_of(programs[pid])
        row = table.setdefault(name.lower(), dict(mechanism=name, programs=[], tries=0, changed_no_dev_output=0,
                                                  failed=0, best=None))
        row['programs'].append(aliases[pid])
        row['tries'] += 1
        if not o.get('eligible_for_frontier'):
            row['failed'] += 1
            continue
        pair = next((f for f in feedback if f['observation_id'] == o['observation_id']), None)
        if pair is not None and not pair['changed_case_indices']:
            row['changed_no_dev_output'] += 1
        gain = sign * (root['fitness'] - o['fitness'])
        if row['best'] is None or gain > row['best']['gain_over_P0']:
            row['best'] = dict(id=aliases[pid], objective=o['fitness'], gain_over_P0=gain,
                               gain_percent=round(100.0 * gain / abs(root['fitness']), 3) if root['fitness'] else None)
    return list(table.values())


SPACE_FIELDS = ('hypothesis', 'expected', 'conditions')
MAX_SPACE = 10


def clean_space(entries):
    """Author-written map entries: a name and three short texts."""
    out = []
    for row in entries if type(entries) is list else []:
        if type(row) is dict and isinstance(row.get('name'), str) and row['name'].strip():
            entry = dict(name=mechanism_name(row['name']))
            entry.update({k: clip(row[k], 320) for k in SPACE_FIELDS if isinstance(row.get(k), str) and row[k].strip()})
            out.append(entry)
    return out


def merge_space(space, updates):
    """Upsert map entries by name (case-insensitive); returns (space, changed names)."""
    space = copy.deepcopy(space)
    changed = []
    for entry in updates:
        old = next((row for row in space if row['name'].lower() == entry['name'].lower()), None)
        if old is None:
            if len(space) < MAX_SPACE:
                space.append(entry)
                changed.append(entry['name'])
        else:
            old.update({k: v for k, v in entry.items() if k != 'name'})
            changed.append(old['name'])
    return space, changed


def space_view(space, table):
    """The map entries joined with the system's per-mechanism measurements."""
    keys = ('programs', 'tries', 'changed_no_dev_output', 'failed', 'best')
    status = lambda row: 'measured gain' if row['best'] and row['best']['gain_over_P0'] > 0 else 'no gain yet'
    measured = {row['mechanism'].lower(): row for row in table}
    rows = []
    for entry in space:
        stats = measured.pop(entry['name'].lower(), None)
        row = dict(entry)
        if stats is None:
            row['status'] = 'untested'
        else:
            row.update({k: stats[k] for k in keys}, status=status(stats))
        rows.append(row)
    for stats in measured.values():
        rows.append(dict({k: stats[k] for k in keys}, name=stats['mechanism'], status=status(stats)))
    return rows


EXPECT = re.compile(r'\| expect: (better|same|worse)(?: cases ([0-9,]+))?')
LEDGER_ROWS = 10


def ledger(observations, programs, feedback, lessons, aliases, minimize=True):
    """System-kept mechanism ledger: hypothesis, expectation, measured per-case effect, check, lesson."""
    by_pid = {}
    for o in observations:
        by_pid.setdefault(o['program_id'], o)
    told = {}
    for row in lessons:
        told.setdefault(row['on'], []).append(row['lesson'])
    rows = []
    sign = 1 if minimize else -1
    for o in observations[1:]:
        pid = o['program_id']
        program = programs[pid]
        name = aliases[pid]
        if any(r['id'] == name for r in rows):
            continue
        text = program.get('hypothesis') or ''
        m = EXPECT.search(text)
        expect = None
        if m:
            expect = dict(objective=m.group(1))
            if m.group(2):
                expect['cases'] = [int(x) for x in m.group(2).split(',') if x]
        parents = program.get('occurrences', [{}])[0].get('parents') or []
        parent = by_pid.get(parents[0]) if parents else None
        entry = dict(id=name, parent=aliases[parents[0]] if parents and parents[0] in aliases.by_pid else None,
                     change=clip(EXPECT.sub('', text).strip(' |'), 220), expected=expect)
        if not o.get('eligible_for_frontier'):
            entry.update(measured='failed measurement', check='failed')
        elif parent is None or not parent.get('eligible_for_frontier'):
            entry.update(measured=f'objective {o["fitness"]:g}; no measured parent', check='unpaired')
        else:
            a, b = costs(o), costs(parent)
            same_len = len(a) == len(b)
            better = [i for i, (x, y) in enumerate(zip(a, b)) if sign * (x - y) < 0] if same_len else []
            worse = [i for i, (x, y) in enumerate(zip(a, b)) if sign * (x - y) > 0] if same_len else []
            pair = next((f for f in feedback if f['observation_id'] == o['observation_id']), None)
            changed = len(pair['changed_case_indices']) if pair is not None else len(better) + len(worse)
            gain = sign * (parent['fitness'] - o['fitness'])
            entry['measured'] = dict(objective_change=o['fitness'] - parent['fitness'], better_cases=better,
                                     worse_cases=worse, outputs_changed=changed)
            if not changed:
                check = 'not activated'
            elif expect is None:
                check = 'no expectation given'
            else:
                want = expect['objective']
                ok = gain > 0 if want == 'better' else gain < 0 if want == 'worse' else gain == 0
                check = 'confirmed' if ok else 'refuted'
                if expect.get('cases'):
                    moved = worse if want == 'worse' else better
                    hit = [i for i in expect['cases'] if i in moved]
                    other = [i for i in better + worse if i not in expect['cases']]
                    entry['case_check'] = (f'{len(hit)}/{len(expect["cases"])} expected cases moved as expected; '
                                           f'{len(other)} other cases changed')
                    if ok and len(hit) < len(expect['cases']):
                        check = 'partly'
            entry['check'] = check
        if name in told:
            entry['lesson'] = [clip(x, 300) for x in told[name][-2:]]
        rows.append(entry)
    return dict(entries=rows[-LEDGER_ROWS:], older_entries_not_shown=max(0, len(rows) - LEDGER_ROWS))


def compact_cases(value):
    """Round floats to three decimals; integers and structure are unchanged."""
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, list):
        return [compact_cases(v) for v in value]
    if isinstance(value, dict):
        return {k: compact_cases(v) for k, v in value.items()}
    return value


def build_view(*, arm, config, observations, programs, feedback, notes, show, decision_index,
               decisions_total, evaluations_left, last_parent, last_problem, minimize=True):
    root = config['initial_source_sha256']
    lite = arm in LITE_ARMS
    first = decision_index == 1
    aliases = Aliases(observations, root)
    obs_by_pid = {}
    for row in observations:
        obs_by_pid.setdefault(row['program_id'], row)
    valid = [o for o in observations if o.get('eligible_for_frontier')]
    best = min(valid, key=lambda o: o['fitness'] if minimize else -o['fitness']) if valid else None
    if arm == 'open_llmsr':
        return llmsr_view(config, observations, programs, aliases, obs_by_pid, valid, minimize, last_problem)
    if arm in ('open_naive', 'open_diag', 'open_diag2', 'open_mca', 'open_diagx', 'open_diags', 'open_diagi', 'open_proc', 'open_procd', 'open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab', 'open_alediag'):
        if best is not None:
            best = next(o for o in valid if o['fitness'] == best['fitness'])
        view, aliases, shown = naive_view(config, observations, programs, aliases, obs_by_pid, best, decision_index,
                                          decisions_total, evaluations_left, last_problem)
        if arm == 'open_diagi':
            view['data_geometry'] = data_geometry(config)
        if arm in ('open_proc', 'open_procd'):
            view['research_ledger'] = research_ledger(notes, observations, aliases)
        if arm == 'open_labml' and best is not None:
            diag = class_diagnostics(config, best)
            if diag is not None:
                view['dev_diagnostics'] = dict(program=aliases[best['program_id']], **diag)
        if arm in ('open_labn', 'open_labnl', 'open_labml', 'open_alelab') and config.get('analysis_notebook'):
            view['analysis_notebook'] = (config['analysis_notebook'][-NOTEBOOK_SHOWN:] if arm == 'open_labn' else
                                         [dict(e, output=e['output'][:300]) for e in config['analysis_notebook'][-4:]])
        if arm in ('open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab') and config.get('analysis_output'):
            out = config['analysis_output']
            view['analysis_output'] = dict(on=aliases[out['program_id']] if out['program_id'] in obs_by_pid else None,
                                           text=(out.get('text') or '')[:1500 if arm in ('open_labc', 'open_labnl', 'open_labml', 'open_alelab') else 2000], **({'error': out['error']} if out.get('error') else {}))
        if arm in ('open_diag', 'open_mca', 'open_diagx', 'open_diags', 'open_diagi', 'open_procd', 'open_labd', 'open_labf', 'open_labh', 'open_labn', 'open_labw', 'open_labp', 'open_labnl') and best is not None:
            diag = {aliases[best['program_id']]: residual_diagnostics(config, best, shapes=arm == 'open_diags')}
            latest = observations[-1]
            if latest['program_id'] != best['program_id']:
                diag[aliases[latest['program_id']]] = residual_diagnostics(config, latest)
            view['residual_diagnostics'] = {k: v for k, v in diag.items() if v is not None}
        if arm in ('open_alelab', 'open_alediag') and best is not None:
            diag = {aliases[best['program_id']]: case_diagnostics(config, best, stderr=True)}
            latest = observations[-1]
            if latest['program_id'] != best['program_id']:
                diag[aliases[latest['program_id']]] = case_diagnostics(config, latest)
            view['case_diagnostics'] = {k: v for k, v in diag.items() if v is not None}
        check = config.get('extrapolation_check')
        if arm == 'open_diagx' and best is not None and check and check['program_id'] == best['program_id']:
            view['extrapolation_check'] = dict(program=aliases[best['program_id']], nmse=check['nmse'], by_input=check['by_input'])
        account = config.get('mechanism_account')
        if arm == 'open_mca' and best is not None and account and account['program_id'] == best['program_id']:
            view['mechanism_account'] = dict(
                program=aliases[best['program_id']], nmse=account['nmse'], mechanisms=account['mechanisms'],
                tests=[dict(test=t['test'], on=aliases[t['program_id']], nmse_before=t['nmse_before'],
                            nmse_with=t['nmse_with'], method=t['method'], **({'error': t['error']} if t.get('error') else {}))
                       for t in account['tests'][-MCA_SHOWN_TESTS:] if t['program_id'] in obs_by_pid])
        if arm in ('open_diag2', 'open_labc') and best is not None:
            diag = compact_diagnostics(config, best)
            if diag is not None:
                view['residual_diagnostics'] = dict(program=aliases[best['program_id']], **diag)
        return view, aliases, shown
    table = []
    for row in observations:
        pid = row['program_id']
        program = programs[pid]
        parents = program['occurrences'][0]['parents'] if program.get('occurrences') else []
        parent = parents[0] if parents else None
        entry = dict(id=aliases[pid], decision=row.get('round'), parent=aliases[parent] if parent in aliases.by_pid else None,
                     objective=row['fitness'] if row.get('eligible_for_frontier') else None)
        if not row.get('eligible_for_frontier'):
            entry['failed'] = clip(row.get('error') or 'invalid or incomplete measurement', 240)
        if parent in obs_by_pid and row.get('eligible_for_frontier') and obs_by_pid[parent].get('eligible_for_frontier'):
            entry['delta_vs_parent'] = row['fitness'] - obs_by_pid[parent]['fitness']
            entry['cases_vs_parent'] = compare(row, obs_by_pid[parent], minimize)
        pair = next((f for f in feedback if f['observation_id'] == row['observation_id']), None)
        if pair is not None:
            entry['outputs_changed_vs_parent'] = len(pair['changed_case_indices'])
        hyp = program.get('hypothesis') if arm != 'open_ledger' else None
        if hyp:
            entry['hypothesis'] = clip(hyp, 160 if lite else TEXT)
        if arm == 'open_probe':
            entry['lines'] = code_lines(program['source'])
        if arm in ('open_probe', 'open_deep', 'open_space') and pid != root:
            entry['mechanism'] = mechanism_of(program)
        if row.get('cost'):
            entry['cpu_seconds'] = round(row['cost'].get('cpu_seconds', 0), 2)
        if arm == 'open_cold3' and row.get('raw_rows'):
            times = [r['seconds'] for r in row['raw_rows'] if isinstance(r.get('seconds'), (int, float))]
            if times:
                entry['max_case_seconds'] = round(max(times), 4)
        table.append(entry)
    latest = observations[-1] if observations else None
    wanted = [root] if not lite or first else []
    if best:
        wanted.append(best['program_id'])
    if latest and arm not in ('open_lite2', 'open_cold', 'open_cmem', 'open_cold2', 'open_cold3'):
        wanted.append(latest['program_id'])
        lp = programs[latest['program_id']].get('occurrences', [{}])[0].get('parents') or []
        if not lite:
            wanted.extend(lp[:1])
    if arm == 'open_deep' and latest:
        # The whole latest batch (same decision round) is shown, so any of its programs can be a parent.
        wanted = [root] + ([best['program_id']] if best else []) + [
            o['program_id'] for o in observations if o.get('round') == latest.get('round')]
    wanted.extend(aliases.by_alias[a] for a in show if a in aliases.by_alias)
    shown = []
    for pid in wanted:
        if pid not in shown and pid in obs_by_pid:
            shown.append(pid)
    shown = shown[:MAX_SHOWN + (2 if arm == 'open_deep' else 0)]
    aliases.invalid = {pid for pid, row in obs_by_pid.items() if not row.get('eligible_for_frontier')}
    sources = {aliases[pid]: programs[pid]['source'] for pid in shown}
    case_rows = {}
    for pid in shown:
        c = costs(obs_by_pid[pid])
        if c:
            case_rows[aliases[pid]] = c
    view = dict(
        budget=dict(decision=decision_index, of=decisions_total, decisions_after_this=decisions_total - decision_index,
                    evaluations_left_including_this=evaluations_left),
        best=dict(id=aliases[best['program_id']], objective=best['fitness']) if best else None,
        measurements=table,
        per_case_objective=case_rows,
        measured_line_hint=(line_hint(observations, programs, feedback, aliases, minimize) if arm == 'open_line'
                            else hint(observations, programs, feedback, last_parent, root, aliases)),
        sources=sources,
        task_rules=config['task_contract']['common_research'],
    )
    contract = config['task_contract']
    if 'public_dev_cases' in contract and arm in SAMPLE_ARMS and not first:
        view['public_dev_cases'] = dict(note=f'{SAMPLE} of {len(contract["public_dev_cases"])} DEV instances; all were shown in decision 1',
                                        sample=compact_cases(contract['public_dev_cases'][:SAMPLE]))
    elif 'public_dev_cases' in contract and lite and not first:
        view['public_dev_cases'] = 'unchanged; shown in decision 1'
    elif 'public_dev_cases' in contract:
        view['public_dev_cases'] = contract['public_dev_cases']
    else:
        # Tasks without public cases (ML) expose their remaining contract fields as given.
        view['task'] = {k: v for k, v in contract.items() if k not in ('interface', 'objective', 'common_research')}
    if last_problem:
        view['problem_with_your_last_reply'] = last_problem
    if arm in ('open_mech', 'open_mech_e', 'open_act', 'open_port') + COLD_ARMS or arm in MEMORY_ARMS:
        view['notes'] = notes
    if arm in ('open_probe', 'open_deep'):
        view['mechanism_table'] = mechanism_table(observations, programs, feedback, aliases, minimize)
    if arm == 'open_space':
        view['mechanism_space'] = space_view(notes, mechanism_table(observations, programs, feedback, aliases, minimize))
    if arm == 'open_deep':
        batches = -(-evaluations_left // BATCH)
        view['budget'] = dict(decision=decision_index, of=decision_index - 1 + batches, programs_per_decision=BATCH,
                              evaluations_left_including_this=evaluations_left)
        view['previous_analysis'] = notes[-2:]
    if arm == 'open_ledger':
        view['mechanism_ledger'] = ledger(observations, programs, feedback, notes, aliases, minimize)
    if arm in CMEM_ARMS:
        view['in_search_mechanisms'] = in_search_record(observations, programs, aliases, minimize)
    if arm in MEMORY_ARMS:
        memory = config['open_memory']
        keep = MEMORY_VARIANTS[arm][1] if arm in MEMORY_VARIANTS else ('parent_delta', 'hypothesis', 'code_change')
        if lite and not first and 'MEMORY' not in show:
            view['prior_mechanism_evidence'] = dict(
                compact_index=True,
                largest_gains=[dict(parent_delta=e['parent_delta'], hypothesis=clip(e['hypothesis'], 140)) for e in memory['largest_gains']],
                largest_losses=[dict(parent_delta=e['parent_delta'], hypothesis=clip(e['hypothesis'], 140)) for e in memory['largest_losses']])
        else:
          view['prior_mechanism_evidence'] = dict(
            searches=memory['searches'], measured_changes=memory['measured_changes'],
            largest_gains=[{k: e[k] for k in keep} for e in memory['largest_gains']],
            largest_losses=[{k: e[k] for k in keep} for e in memory['largest_losses']])
    if arm == 'open_best' or (arm in BEST_ARMS and lite and first):
        view['best_known_program'] = dict(root_gain_elsewhere=config['open_best']['root_gain'], source=config['open_best']['source'])
    return view, aliases, set(sources)


class ReplyError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def apply_edits(source, edits):
    if type(edits) is not list or not edits:
        raise ReplyError('EDITS_SHAPE', 'edits must be a nonempty list of {find, replace}.')
    for k, edit in enumerate(edits):
        if type(edit) is not dict or not isinstance(edit.get('find'), str) or not isinstance(edit.get('replace'), str):
            raise ReplyError('EDITS_SHAPE', f'edits[{k}] needs string find and replace.')
        count = source.count(edit['find'])
        if not edit['find'] or count != 1:
            raise ReplyError('EDIT_NOT_UNIQUE', f'edits[{k}].find occurs {count} times in the parent source; it must occur exactly once.')
        source = source.replace(edit['find'], edit['replace'], 1)
    return source


def merge_notes(notes, updates):
    """Upsert author notes by id; keep at most MAX_NOTES, newest last. Returns (notes, changed_ids)."""
    if updates is None:
        return notes, []
    if type(updates) is not list:
        raise ReplyError('NOTES_SHAPE', 'notes must be a list of objects with an id.')
    notes = copy.deepcopy(notes)
    changed = []
    for row in updates:
        if type(row) is not dict or not isinstance(row.get('id'), str) or not row['id'].strip():
            raise ReplyError('NOTES_SHAPE', 'each note needs a string id.')
        clean = {k: clip(v, NOTE_CHARS) if k != 'evidence' else [str(x) for x in v][:8] if isinstance(v, list) else []
                 for k, v in row.items() if k in ('id', 'question', 'claim', 'status', 'evidence', 'next')}
        notes = [n for n in notes if n['id'] != clean['id']]
        if clean.get('status') != 'dropped':
            notes.append(clean)
        changed.append(clean['id'])
    return notes[-MAX_NOTES:], changed


def mechanism_name(value):
    name = ' '.join(str(value).replace('[', ' ').replace(']', ' ').split())[:60] if isinstance(value, str) else ''
    return name or 'unnamed'


def translate(reply, *, arm, aliases, shown, programs, root, first=False):
    """Return (native_decision, record). Raises ReplyError for unusable replies."""
    if type(reply) is not dict:
        raise ReplyError('REPLY_OBJECT', 'Return one JSON object.')
    if arm in ('open_naive', 'open_diag', 'open_diag2', 'open_llmsr', 'open_mca', 'open_diagx', 'open_diags', 'open_diagi', 'open_proc', 'open_procd', 'open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab', 'open_alediag'):
        source = reply.get('source')
        if not isinstance(source, str) or not source.strip():
            raise ReplyError('SOURCE', 'Return {"source": "<complete program>"}.')
        if CPP_TASK:
            source = carry_cpp(source)
        if arm in ('open_proc', 'open_procd') and not (isinstance(reply.get('mechanism'), str) and reply['mechanism'].strip()):
            raise ReplyError('MECHANISM', 'Name the mechanism this program tests in "mechanism".')
        parent = getattr(aliases, 'best', aliases.by_alias['P0'])
        record = dict(decision='EVALUATE', show=[], mode='source', parent=aliases[parent], parent_sha256=parent)
        if arm == 'open_mca':
            record['tests_raw'] = reply.get('test')
        if arm in ('open_labn', 'open_labnl', 'open_labml', 'open_alelab') and isinstance(reply.get('purpose'), str):
            record['purpose'] = clip(reply['purpose'].strip(), 160)
        if arm in ('open_tool', 'open_labd', 'open_labf', 'open_labh', 'open_labc', 'open_labn', 'open_labw', 'open_labp', 'open_labnl', 'open_labml', 'open_alelab') and isinstance(reply.get('analysis'), str) and reply['analysis'].strip():
            record['analysis_raw'] = reply['analysis'][:8000]
        if arm in ('open_proc', 'open_procd'):
            record.update(mechanism=clip(reply['mechanism'].strip(), 200), prediction=clip(str(reply.get('prediction') or ''), 160),
                          lesson=clip(str(reply.get('lesson') or ''), 200))
        return dict(action='GENERATE_NEW', reason='naive iteration', evidence_refs=[], parent_ids=[parent],
                    execute_indices=[0], programs=[dict(source=source, parent_id=parent)]), record
    decision = reply.get('decision')
    record = dict(decision=decision, show=[a for a in reply.get('show', []) if isinstance(a, str)][:2]
                  if isinstance(reply.get('show'), list) else [])
    if arm in ('open_mech', 'open_mech_e', 'open_act', 'open_port') + COLD_ARMS or arm in MEMORY_ARMS:
        record['notes_update'] = reply.get('notes')
    elif 'notes' in reply:
        record['ignored_notes'] = True
    if arm == 'open_ledger' and isinstance(reply.get('lesson'), str) and reply['lesson'].strip():
        record['lesson'] = clip(reply['lesson'].strip(), 400)
    if arm == 'open_space':
        record['space_update'] = clean_space(reply.get('mechanism_space')) + clean_space(reply.get('space_update'))
    reason = clip(reply.get('reason') or reply.get('hypothesis') or '', 600) or 'author decision'
    if decision == 'ABSTAIN':
        return dict(action='FINALIZE', reason=reason, evidence_refs=[]), record
    if decision != 'EVALUATE':
        raise ReplyError('DECISION', 'decision must be EVALUATE or ABSTAIN.')
    if arm == 'open_deep':
        batch = reply.get('programs')
        if type(batch) is not list or not 1 <= len(batch) <= BATCH or any(type(x) is not dict for x in batch):
            raise ReplyError('BATCH', f'programs must list 1 to {BATCH} program objects.')
        alias = reply.get('parent', 'P0')
        if alias not in aliases.by_alias:
            raise ReplyError('PARENT', f'parent {alias!r} is not a measured alias.')
        parent = aliases.by_alias[alias]
        # A parent whose own measurement failed cannot be a native parent: pair the batch with the root.
        native_parent = aliases.by_alias['P0'] if parent in getattr(aliases, 'invalid', ()) else parent
        out, seen = [], set()
        for k, x in enumerate(batch):
            has_source, has_edits = isinstance(x.get('source'), str), 'edits' in x
            if has_source == has_edits:
                raise ReplyError('CHANGE', f'programs[{k}] needs exactly one of a complete "source" or "edits".')
            if has_edits:
                if alias not in shown:
                    raise ReplyError('EDIT_PARENT_HIDDEN', f'{alias} source was not shown; submit full source.')
                source = apply_edits(programs[parent]['source'], x['edits'])
            else:
                source = x['source']
            if not source.strip():
                raise ReplyError('EMPTY_SOURCE', f'programs[{k}] source is empty.')
            if source in seen:
                continue
            seen.add(source)
            hyp = clip(x.get('hypothesis'), 800) or ''
            if x.get('prediction'):
                hyp = (hyp + ' | prediction: ' + clip(x['prediction'], 300)).strip(' |')
            out.append(dict(source=source, parent_id=native_parent,
                            hypothesis=f'[mech: {mechanism_name(x.get("mechanism"))}] ' + hyp))
        analysis = reply.get('analysis')
        record.update(parent=alias, parent_sha256=native_parent, mode='batch', portfolio=len(out),
                      analysis=clip(analysis, 2400) if analysis else None,
                      edits=sum('edits' in x for x in batch))
        reason = clip((analysis or {}).get('plan') if isinstance(analysis, dict) else analysis, 600) or 'author decision'
        return dict(action='GENERATE_NEW', reason=reason, evidence_refs=[], parent_ids=[native_parent],
                    execute_indices=list(range(len(out))), programs=out), record
    if arm in ('open_port', 'open_probe') and first and isinstance(reply.get('programs'), list):
        batch = reply['programs']
        if not 1 <= len(batch) <= 3 or any(type(x) is not dict or not isinstance(x.get('source'), str)
                                           or not x['source'].strip() for x in batch):
            raise ReplyError('PORTFOLIO', 'programs must list 1 to 3 objects with a complete "source".')
        parent = aliases.by_alias['P0']
        out = []
        for x in batch:
            hyp = clip(x.get('hypothesis'), 800) or ''
            if x.get('prediction'):
                hyp = (hyp + ' | prediction: ' + clip(x['prediction'], 300)).strip(' |')
            if arm == 'open_probe':
                hyp = f'[mech: {mechanism_name(x.get("mechanism"))}] ' + hyp
            out.append(dict(source=x['source'], parent_id=parent, **({'hypothesis': hyp} if hyp else {})))
        record.update(parent='P0', parent_sha256=parent, mode='portfolio', portfolio=len(out))
        return dict(action='GENERATE_NEW', reason=reason, evidence_refs=[], parent_ids=[parent],
                    execute_indices=list(range(len(out))), programs=out), record
    alias = reply.get('parent', 'P0')
    if alias not in aliases.by_alias:
        raise ReplyError('PARENT', f'parent {alias!r} is not a measured alias.')
    parent = aliases.by_alias[alias]
    has_source, has_edits = isinstance(reply.get('source'), str), 'edits' in reply
    if has_source == has_edits:
        raise ReplyError('CHANGE', 'Give exactly one of a complete "source" or "edits".')
    if has_edits:
        if alias not in shown:
            raise ReplyError('EDIT_PARENT_HIDDEN', f'{alias} source was not shown; use "show" first or submit full source.')
        source = apply_edits(programs[parent]['source'], reply['edits'])
        record['mode'] = 'edits'
        record['edit_count'] = len(reply['edits'])
    else:
        source = reply['source']
        record['mode'] = 'source'
    if not source.strip():
        raise ReplyError('EMPTY_SOURCE', 'The program source is empty.')
    hypothesis = clip(reply.get('hypothesis'), 1200) or ''
    if reply.get('prediction'):
        hypothesis = (hypothesis + ' | prediction: ' + clip(reply['prediction'], 400)).strip(' |')
    if arm in ('open_probe', 'open_space'):
        record['mechanism'] = mechanism_name(reply.get('mechanism'))
        hypothesis = f'[mech: {record["mechanism"]}] ' + hypothesis
    if arm == 'open_ledger':
        expect = reply.get('expect')
        if type(expect) is not dict or expect.get('objective') not in ('better', 'same', 'worse'):
            raise ReplyError('EXPECT', 'expect must be {"objective": "better|same|worse", "cases": [...]}.')
        cases = expect.get('cases') if isinstance(expect.get('cases'), list) else []
        cases = sorted({c for c in cases if type(c) is int and c >= 0})[:20]
        hypothesis = hypothesis + f' | expect: {expect["objective"]}' + (' cases ' + ','.join(map(str, cases)) if cases else '')
        record['expect'] = dict(objective=expect['objective'], cases=cases)
    program = dict(source=source, parent_id=parent)
    if hypothesis:
        program['hypothesis'] = hypothesis
    record.update(parent=alias, parent_sha256=parent)
    return dict(action='GENERATE_NEW', reason=reason, evidence_refs=[], parent_ids=[parent],
                execute_indices=[0], programs=[program]), record


# ---------------- arms of the controlled analyses (equation discovery) ----------------
NAIVE_RETURN = 'Return one JSON object only: {"source":"<complete program>"}\n'
PROCESS = '''
Work from your experiment ledger. The state has experiment_ledger: one row for each earlier reply, with your plan,
expected change, rationale and choice, and the DEV objective the system measured for that program (filled in by the
system). Read it first. In each reply state in "plan", in one sentence, the structure this program tests; in
"expected" the change in the DEV objective you expect; in "rationale" why; and choose in "choice" one of "continue"
(refine the current line), "pivot" (change one structural part of it) or "restart" (start a new structure). If the
last two programs did not improve the best DEV objective, first compare one alternative path in your rationale before
you choose. Submit exactly one program. plan, expected and rationale are cut at 160 characters each; the ledger shows
at most the last 12 rows.
'''
PROC_FIELDS = '"plan":"<one sentence>","expected":"<expected change>","rationale":"<why>","choice":"continue|pivot|restart",'
PROC_CHOICES = ('continue', 'pivot', 'restart')
PROC_ROWS = 12
PROC_CHARS = 160
FIXTOOL = '''
You may also include "analysis": true to request the system's fixed residual analysis of the current best program.
Before your next decision the system runs it in the sandbox on the DEV rows and shows, always in this order: (1) the
mean and RMS residual (target - prediction, in units of the target's standard deviation) in quantile bins of each
input and of the predicted value; (2) the largest correlations of the residual with squares, pairwise products,
logarithms and periodic functions of the inputs; (3) whether the strongest of these associations, found on the even
DEV rows, holds on the odd DEV rows. Its output appears in the next state as analysis_output (the first 1500
characters). It costs no evaluation.
'''
TOKEN_LIMIT = 40000
BUDGET40K = '''
This search has a budget of 40,000 tokens: the input and output tokens of all your model calls added up, and at most
50 evaluations. state.token_budget shows the tokens used and left before this reply. A reply that takes the total past
the budget is not evaluated, and the search stops there. The delivery rule is unchanged.
'''
BUDGET_ARMS = ('open_naive40k', 'open_labnl40k')
PROC_ARMS = ('open_procb', 'open_procw')


def controlled_instructions(arm, head):
    if arm == 'open_toolnl':
        assert head.count(DIAG) == 1
        head = head.replace(DIAG, '')
    if arm in PROC_ARMS:
        ret = NAIVE_RETURN if arm == 'open_procb' else NOTEBOOK_RETURN
        assert head.count(ret) == 1, arm
        head = head.replace(ret, PROCESS + '\n' + ret.replace('{"source"', '{' + PROC_FIELDS + '"source"'))
    if arm == 'open_labfix':
        assert head.count(TOOL) == 1 and head.count(NOTEBOOK_RETURN) == 1
        head = head.replace(TOOL, FIXTOOL).replace(
            NOTEBOOK_RETURN, NOTEBOOK_RETURN.replace('"analysis":"<optional source of analyze>"', '"analysis":true|false'))
    if arm in BUDGET_ARMS:
        ret = NAIVE_RETURN if arm == 'open_naive40k' else NOTEBOOK_RETURN
        assert head.count(ret) == 1, arm
        head = head.replace(ret, BUDGET40K + '\n' + ret)
    return head


def proc_fields(reply):
    """The ledger fields of a process-arm reply, clipped; compliance flags kept for the format audit."""
    row, bad = {}, []
    for k in ('plan', 'expected', 'rationale'):
        v = reply.get(k) if isinstance(reply, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = str(v)
        if not (isinstance(v, str) and v.strip()):
            bad.append(k)
            v = None
        elif len(v.strip()) > PROC_CHARS:
            bad.append(k + '_long')
        row[k] = clip(v.strip(), PROC_CHARS) if v else None
    c = reply.get('choice') if isinstance(reply, dict) else None
    c = c.strip().lower() if isinstance(c, str) else None
    if c not in PROC_CHOICES:
        bad.append('choice')
        c = None
    row['choice'] = c
    return row, bad


def experiment_ledger(rows, observations, aliases):
    out = []
    for r in rows[-PROC_ROWS:]:
        k = r['obs_index']
        obs = observations[k] if k < len(observations) else None
        out.append(dict(id=aliases[obs['program_id']] if obs else None, plan=r['plan'], expected=r['expected'],
                        rationale=r['rationale'], choice=r['choice'],
                        measured=(obs['fitness'] if obs.get('eligible_for_frontier') else 'failed') if obs else 'not evaluated'))
    return out


FIXED_ANALYZE = """def analyze(X, y, pred, names):
    import numpy as np
    X = np.asarray(X, float); y = np.asarray(y, float); p = np.asarray(pred, float)
    if X.ndim == 1:
        X = X[:, None]
    names = list(names) if names is not None and len(names) == X.shape[1] else ['x%d' % j for j in range(X.shape[1])]
    sy = float(np.std(y)) or 1.0
    r = (y - p) / sy
    ok = np.isfinite(r) & np.isfinite(X).all(axis=1)
    X, r, p = X[ok], r[ok], p[ok]
    n = len(r)
    out = ['rows %d  rms %.3g  mean %.3g (units of sd(target))' % (n, float(np.sqrt(np.mean(r * r))), float(np.mean(r)))]
    out.append('(1) residual by quantile bin (low -> high): mean | rms')
    cols = [(names[j], X[:, j]) for j in range(X.shape[1])] + [('prediction', p)]
    for name, v in cols:
        q = np.quantile(v, [0.2, 0.4, 0.6, 0.8])
        b = np.searchsorted(q, v, side='right')
        m = [float(np.mean(r[b == k])) if np.any(b == k) else float('nan') for k in range(5)]
        s = [float(np.sqrt(np.mean(r[b == k] ** 2))) if np.any(b == k) else float('nan') for k in range(5)]
        out.append('%s: %s | %s' % (name[:12], ' '.join('%.2f' % x for x in m), ' '.join('%.2f' % x for x in s)))
    feats = {}
    for j, a in enumerate(names):
        x = X[:, j]
        feats[a + '^2'] = x * x
        ax = np.abs(x)
        if np.all(ax > 0):
            feats['log|' + a + '|'] = np.log(ax)
        span = float(np.max(x) - np.min(x))
        if span > 0:
            for k in (1, 2, 4, 8, 16):
                w = 2 * np.pi * k / span
                feats['sin(%d*2pi*%s/range)' % (k, a)] = np.sin(w * x)
                feats['cos(%d*2pi*%s/range)' % (k, a)] = np.cos(w * x)
        for i in range(j + 1, len(names)):
            feats[names[i] + '*' + a] = X[:, i] * x

    def corr(f, rr):
        f = f - np.mean(f); rr = rr - np.mean(rr)
        d = float(np.sqrt(np.sum(f * f) * np.sum(rr * rr)))
        return float(np.sum(f * rr)) / d if d > 0 else 0.0
    cs = sorted(((corr(f, r), k) for k, f in feats.items() if np.all(np.isfinite(f))), key=lambda t: -abs(t[0]))
    out.append('(2) largest |corr(residual, basis)|:')
    out.append('  '.join('%s %.2f' % (k, c) for c, k in cs[:8]) or 'none')
    ev, od = np.arange(n) % 2 == 0, np.arange(n) % 2 == 1
    ce = sorted(((corr(f[ev], r[ev]), k) for k, f in feats.items() if np.all(np.isfinite(f))), key=lambda t: -abs(t[0]))
    if ce and od.sum() > 2:
        c0, k0 = ce[0]
        c1 = corr(feats[k0][od], r[od])
        held = (c0 * c1 > 0) and abs(c1) >= 0.5 * abs(c0)
        out.append('(3) strongest on even rows: %s %.2f; on odd rows %.2f -> %s' % (k0, c0, c1, 'holds' if held else 'does not hold'))
    else:
        out.append('(3) not enough rows')
    print('\\n'.join(out))
"""


# ---------------- AlgoTune boards (Python programs, run time is the score) ----------------
# The method is the program arm unchanged: same steps, budgets, views, edits and refusals. Only the domain interface
# differs: Python instead of C++, and the texts speak of run time instead of contest scores.
PYTHON_PROGRAMS = False
ALGOTUNE_TEXTS = dict(
    ALEDIAG='''
The state also has case_diagnostics for the best program (and the latest, when different), measured
by the system on the DEV cases: for each case [index, reference solver's time in ms, case score (1000 x
speedup), seconds used, result when not accepted]; the message for the cases that were not accepted; and
the correlation of the score with the reference time. These are measurements, not instructions.
''',
    ALETOOL='''
You may also include "analysis": the source of a Python function analyze(cases), which may use every
package listed in the task. Before your next decision the system runs it in the sandbox, on one core, with
the DEV cases of the current best program: cases is a list with one dict per DEV case holding "problem"
(the object given to solve, generated when you read it), "reference_ms", "time_ms" (the best program's
measured time), "score", "judge" and "message". "from program import Solver" imports the current best program,
so you can time its stages, profile it or compare kernels on these inputs. What it prints and what it
returns (as text) appear in the next state as analysis_output (the first 1500 characters). It costs no
evaluation (at most 40 CPU seconds, compilation included). Use it to measure whatever would help you improve
the program.
''',
    ALEFIRST='''
This is a performance-engineering task: every answer has to stay valid, and run time is what scores. Write
every program as a strong, complete solver. In particular the first program you build from P0 should already
be a complete, fast design, not a small patch of the reference: a better algorithm or formulation first, then
the fastest way to run it on one core. Later decisions then refine a strong program instead of rebuilding a
weak one. Before your first program is evaluated the system runs it on the first 4 DEV cases; if it does not
run, crashes, exceeds the time limit or returns an invalid solution, it comes back to you with the
error messages (no scores) and that decision is refunded, once per search.
''',
    FIRST2='''You are a world-class performance engineer, and you are very good at algorithms and numerical computing. Your
job is to make one function run as fast as possible while it keeps returning valid solutions (the problem is in the
state, under "task"): what scores is the speedup over the reference solver.

The state is JSON: the task, the starting program P0 (the reference solver) with its measurements on the DEV cases, and
the budget of the search. This step writes the first real program of the search. Make it a strong, complete solver, not
a small patch of P0: analyse what the problem and its validity check require and where the reference spends its time,
then design the approach - typically a better algorithm or formulation first, then the fastest way to run it on one
core - and keep every answer valid. Be thoughtful: explain
your reasoning thoroughly before the code. Later decisions will refine this program, so build it to be improved.

Before it is evaluated the system runs it on the first 4 DEV cases; if it does not run, crashes,
exceeds the time limit or returns an invalid solution, it comes back to you (as your_refused_first_program, with the
error messages, no scores) and that decision is refunded, once per search.

Reply format for this step only: your explanation, then the complete Python program in one ```python code block (the last
```python block of the reply is taken). No JSON is needed for this reply; the following steps use the search's own JSON
reply format.
''',
    EDITS='''
Instead of "source" you may send "edits": an ordered list of {"find": text that occurs exactly once in
the current best program's Python source as shown in sources, "replace": its replacement}. The system
applies them in order to the best program and measures the result like any other program. Edits let
a program grow over the search without rewriting it; a complete "source" is still allowed at any time.
''',
    NOT_COUNTED='a case was not accepted, so the program has no speedup and every case scores 0',
    PRECHECK_VERB='run',
    PYTHON_PROGRAMS=True,
)
CONTEST_TEXTS = {name: globals()[name] for name in ALGOTUNE_TEXTS}


def set_domain(name):
    """Select the program-task texts: 'contest' (ALE-Bench, FrontierCS; the default) or 'algotune'."""
    globals().update({'contest': CONTEST_TEXTS, 'algotune': ALGOTUNE_TEXTS}[name])
