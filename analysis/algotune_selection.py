"""Pre-registered AlgoTune task choice, fixed before any measurement of these tasks. usage: algotune_selection.py ALGOTUNE_SRC
Candidates: the AlgoTune tasks OpenEvolve reports on (names cut off in its figure are resolved to every possible reading; eight tasks
used in development are left out). Eligible: only installed packages, and a best published speedup of at least 2 among AlgoTune's own
agent results (otherwise the reference is near optimal and no method can be told apart). 20 are drawn with seed 20261218."""
import json, os, random, re, statistics as st, sys
src = sys.argv[1]; SEED = 20261218; K = 20
g = json.load(open(src + '/reports/generation.json')); a = json.load(open(src + '/reports/agent_summary.json'))
OE = '''cholesky_factorization count_connected_components cumulative_simpson_1d cumulative_simpson_multid dct_type_I_scipy_fftpack
dijkstra_from_indices dst_type_II_scipy_fftpack edge_expansion eigenvalues_complex eigenvalues_real eigenvectors_complex eigenvectors_real
fft_cmplx_scipy_fftpack generalized_eigenvalues_complex generalized_eigenvalues_real generalized_eigenvectors_complex generalized_eigenvectors_real
graph_laplacian l0_pruning linear_system_solver lu_factorization matrix_exponential matrix_exponential_sparse matrix_multiplication matrix_sqrt
outer_product polynomial_mixed polynomial_real psd_cone_projection qr_factorization sha256_hashing shift_2d svd toeplitz_solver zoom_2d'''.split()
HAVE = set('numpy scipy numba networkx sklearn cvxpy ortools sympy mpmath pandas threadpoolctl'.split()) | set(sys.stdlib_module_names)
def f(x):
    try: return max(1.0, float(x))
    except ValueError: return 1.0
rows, out = [], []
for t in OE:
    d = f'{src}/AlgoTuneTasks/{t}'
    code = ''.join(open(f'{d}/{x}', encoding='utf8').read() for x in sorted(os.listdir(d)) if x.endswith('.py'))
    imp = set(re.findall(r'^\s*(?:from|import)\s+([A-Za-z_]\w*)\S*\s*(?:import\b.*|as\b.*|,.*|#.*)?$', code, re.M)) - {'AlgoTuneTasks', 'AlgoTuner'}
    b = [x['avg_min_ms'] for x in g[t]['baseline_runs'].values() if x.get('success') and x.get('avg_min_ms')]; v = [f(m['final_speedup']) for m in a.get(t, {}).values()]
    cat = re.search(r'Category:\s*(\w+)', open(d + '/description.txt', encoding='utf8').read()).group(1)
    r = dict(category=cat, task=t, n=g[t]['n'], published_reference_ms=round(st.mean(b), 1), published_median=round(st.median(v), 2), published_max=round(max(v), 2), published_agents=len(v),
             missing_packages=sorted(imp - HAVE)); r['eligible'] = not r['missing_packages'] and r['published_max'] >= 2
    rows.append(r)
E = sorted(r['task'] for r in rows if r['eligible']); pick = sorted(random.Random(SEED).sample(E, K))
print(len(rows), 'listed,', len(E), 'eligible; not picked:', sorted(set(E) - set(pick))); print(pick)
json.dump(dict(seed=SEED, rule='see analysis/algotune_selection.py', listed=rows, eligible=E, probe=[{k: v for k, v in r.items() if k not in ('missing_packages', 'eligible')} for r in rows if r['task'] in pick]), open('ALGOTUNE_SELECTION.json', 'w'), indent=1)
