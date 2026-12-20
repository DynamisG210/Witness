"""Offline checks of the Witness author view (no harness, model or sandbox needed).

usage: python -m pytest tests   (or: python tests/test_view.py)
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'witness'))
import lean  # noqa: E402

CONTRACT = {key: f'<{key}>' for key in ('problem', 'variables', 'interface', 'objective', 'parameters', 'runtime', 'visibility')}
LOCKED = ('open_labnl', 'open_alefirst2e', 'open_alefirst3e')


def test_every_arm_has_instructions():
    for arm in lean.ARMS:
        text = lean.instructions(arm, CONTRACT)
        assert isinstance(text, str) and len(text) > 200, arm


def test_locked_arms_offer_all_three_layers():
    for arm in LOCKED:
        text = lean.instructions(arm, CONTRACT)
        assert 'analyze(' in text, arm          # Ask: analysis sandbox
        assert 'analysis_notebook' in text, arm  # Accumulate: lab notebook
    assert 'residual_diagnostics' in lean.instructions('open_labnl', CONTRACT)  # See: residuals
    assert 'case_diagnostics' in lean.instructions('open_alefirst2e', CONTRACT)  # See: per-case evidence


def test_naive_baseline_has_no_evidence_layers():
    text = lean.instructions('open_naive', CONTRACT)
    assert 'analyze(' not in text and 'residual_diagnostics' not in text and 'case_diagnostics' not in text


def test_clip_bounds_text():
    assert len(lean.clip('x' * 500, 10)) <= 12



def test_variants_have_known_bases():
    assert set(lean.BASE_ARM) <= set(lean.ARMS) and set(lean.BASE_ARM.values()) <= set(lean.ARMS)
    assert lean.BASE_ARM['open_alefirst2'] == lean.BASE_ARM['open_alefirst2e'] == 'open_alelab'


def test_alefirst_instructions():
    base = lean.instructions('open_alelab', CONTRACT)
    first2 = lean.instructions('open_alefirst2', CONTRACT)
    first2e = lean.instructions('open_alefirst2e', CONTRACT)
    assert lean.ALEFIRST in first2 and lean.ALEFIRST in first2e and lean.ALEFIRST not in base
    assert lean.EDITS in first2e and lean.EDITS not in first2       # find/replace edits only in alefirst2e
    step = lean.first2_instructions(CONTRACT)
    assert step.startswith(lean.FIRST2) and '<interface>' in step and '<objective>' in step
    assert 'first %d DEV cases' % lean.PRECHECK_CASES in lean.FIRST2


def test_last_cpp_block():
    reply = ('plan\n```cpp\nint helper() { return 1; }\n```\nthen\n```cpp\nint main() { return 0; }\n```\n'
             '```python\nprint(1)\n```\n')
    assert lean.last_cpp_block(reply) == 'int main() { return 0; }\n'
    assert lean.last_cpp_block('```c++\nint main(){}\n```') == 'int main(){}\n'
    assert lean.last_cpp_block('no code here') is None and lean.last_cpp_block(None) is None


def test_merge_notes_and_space():
    notes, changed = lean.merge_notes([], [dict(id='N1', claim='a'), dict(id='N2', claim='b'), dict(id='N1', status='dropped')])
    assert [n['id'] for n in notes] == ['N2'] and changed == ['N1', 'N2', 'N1']
    space, changes = lean.merge_space([], lean.clean_space([dict(name='Reserve [small]', hypothesis='h', expected='e', conditions='c', junk=1),
                                                            dict(name='reserve small', expected='e2'), dict(hypothesis='no name')]))
    assert [r['name'] for r in space] == ['Reserve small'] and space[0]['expected'] == 'e2' and space[0]['hypothesis'] == 'h'
    assert len(changes) == 2


def test_three_openings_share_the_single_opening_texts():
    assert lean.instructions('open_alefirst3e', CONTRACT) == lean.instructions('open_alefirst2e', CONTRACT)
    assert lean.BASE_ARM['open_alefirst3e'] == 'open_alelab'


def test_controlled_arms_change_one_thing():
    text = {arm: lean.instructions(arm, CONTRACT) for arm in ('open_naive', 'open_labnl', 'open_toolnl', 'open_procb', 'open_procw', 'open_labfix')}
    assert 'residual_diagnostics' not in text['open_toolnl'] and 'analysis_notebook' in text['open_toolnl']
    assert 'analyze(' not in text['open_procb'] and 'analyze(' in text['open_procw']
    assert len(set(text.values())) == len(text)
    compile(lean.FIXED_ANALYZE, 'fixed', 'exec')


def test_algotune_domain():
    contest = lean.instructions('open_alefirst3e', CONTRACT)
    try:
        lean.set_domain('algotune')
        algotune = lean.instructions('open_alefirst3e', CONTRACT)
        assert 'C++' not in algotune and 'Python' in algotune and 'analyze(' in algotune
        assert 'C++' not in lean.first2_instructions(CONTRACT)
        assert lean.last_cpp_block('```python\nx = 1\n```') == 'x = 1\n'
    finally:
        lean.set_domain('contest')
    assert lean.instructions('open_alefirst3e', CONTRACT) == contest


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
    print('ok')
