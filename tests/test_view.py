"""Offline checks of the Witness author view (no harness, model or sandbox needed).

usage: python -m pytest tests   (or: python tests/test_view.py)
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'witness'))
import lean  # noqa: E402

CONTRACT = {key: f'<{key}>' for key in ('problem', 'variables', 'interface', 'objective', 'parameters', 'runtime', 'visibility')}
LOCKED = ('open_labnl', 'open_alelab')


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
    assert 'case_diagnostics' in lean.instructions('open_alelab', CONTRACT)     # See: per-case evidence


def test_naive_baseline_has_no_evidence_layers():
    text = lean.instructions('open_naive', CONTRACT)
    assert 'analyze(' not in text and 'residual_diagnostics' not in text and 'case_diagnostics' not in text


def test_clip_bounds_text():
    assert len(lean.clip('x' * 500, 10)) <= 12


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
    print('ok')
