"""Prepare the AlgoTune data directory WITNESS_ALGOTUNE from a local AlgoTune checkout (nothing of AlgoTune is vendored here).
bench/ = the selected tasks' official files unchanged + the base shim; roots/<task>.py = the official reference solver as a
self-contained program with class Solver (the starting program of every method); texts/<task>.json = task text and validity check.
usage: at_bench.py ALGOTUNE_SRC [SELECTION.json]   (default selection: configs/ALGOTUNE_SELECTION.json)"""
import ast, hashlib, json, os, re, shutil, sys
from pathlib import Path
CODE = Path(__file__).resolve().parent; HERE = Path(os.environ.get('WITNESS_ALGOTUNE', 'data/algotune')).resolve(); HERE.mkdir(parents=True, exist_ok=True)
SRC = Path(sys.argv[1]) / 'AlgoTuneTasks'
shutil.copyfile(sys.argv[2] if len(sys.argv) > 2 else CODE.parent / 'configs/ALGOTUNE_SELECTION.json', HERE / 'SELECTION.json')
tasks = [p['task'] for p in json.loads((HERE / 'SELECTION.json').read_text())['probe']]
B = HERE / 'bench/AlgoTuneTasks'; shutil.rmtree(HERE / 'bench', ignore_errors=True); B.mkdir(parents=True)
(HERE / 'roots').mkdir(exist_ok=True); (HERE / 'texts').mkdir(exist_ok=True)
(B / '__init__.py').write_text(''); shutil.copyfile(CODE / 'at_task_base.py', B / 'base.py')
def names(node): return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {n.value.id for n in ast.walk(node) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
def selfs(node): return {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self'}
def seg(text, node):
    L = text.splitlines(keepends=True); first = min([node.lineno] + [d.lineno for d in getattr(node, 'decorator_list', [])])
    return ''.join(L[first - 1:node.end_lineno])
man = {}


def _threadpool(s):
    """The official module-level optional import of threadpool_limits, which the extraction above drops."""
    a = '\n\ndef _single_thread_blas():'; assert s.count(a) == 1 and 'threadpoolctl' not in s
    return s.replace(a, '\ntry:\n    from threadpoolctl import threadpool_limits\nexcept Exception:\n    threadpool_limits = None\n' + a)


def _dijkstra(s):
    """The two attributes the official __init__ sets."""
    a = 'class Solver:\n'; assert s.count(a) == 1 and 'self.directed = ' not in s
    return s.replace(a, a + '    def __init__(self):\n        self.directed = False\n        self.min_only = True  # Only compute distances\n\n')


FIX = dict(polynomial_mixed=_threadpool, polynomial_real=_threadpool, dijkstra_from_indices=_dijkstra)
for t in tasks:
    shutil.copytree(SRC / t, B / t); (B / t / '__init__.py').touch()
    text = (SRC / t / (t + '.py')).read_text(encoding='utf8'); tree = ast.parse(text)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and any('register_task' in ast.dump(d) for d in n.decorator_list))
    meth = {n.name: n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    attrs = {tg.id: n for n in cls.body if isinstance(n, ast.Assign) for tg in n.targets if isinstance(tg, ast.Name)}
    need, todo = [], ['solve']
    while todo:
        m = todo.pop(0)
        if m in need: continue
        assert m in meth or m in attrs, (t, m); need.append(m)
        if m in meth: todo += sorted(x for x in selfs(meth[m]) if x in meth or x in attrs)
    body = ''.join(seg(text, attrs[m]) for m in need if m in attrs) + '\n'.join(seg(text, n) for k, n in meth.items() if k in need)
    used = set().union(*(names(meth[m]) for m in need if m in meth))
    tops = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n is not cls: tops[n.name] = n
        if isinstance(n, ast.Assign):
            for tg in n.targets:
                if isinstance(tg, ast.Name): tops[tg.id] = n
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name): tops[n.target.id] = n
    grow = True; keep = set()
    while grow:
        new = {k for k in tops if k in used and k not in keep}; grow = bool(new); keep |= new
        for k in new: used |= names(tops[k])
    imps = []
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)) and 'AlgoTune' not in (getattr(n, 'module', '') or ''):
            got = [a for a in n.names if (a.asname or a.name.split('.')[0]) in used]
            if not got: continue
            part = ', '.join(a.name + (' as ' + a.asname if a.asname else '') for a in got)
            imps.append(('from %s import %s' % (n.module, part)) if isinstance(n, ast.ImportFrom) else 'import ' + part)
    seen = []; [seen.append(tops[k]) for k in tops if k in keep and tops[k] not in seen]
    prog = '\n'.join(imps) + '\n\n\n' + ''.join(seg(text, n) + '\n\n' for n in seen) + 'class Solver:\n' + body
    prog = re.sub(r'\n{4,}', '\n\n\n', prog).rstrip() + '\n'; compile(prog, t, 'exec')
    (HERE / 'roots' / (t + '.py')).write_text(prog, encoding='utf8', newline='\n')
    check = [m for m in ('is_solution',)]; extra = sorted(x for x in selfs(meth['is_solution']) if x in meth and x not in need)
    helpers = [seg(text, meth[x]) for x in extra]
    (HERE / 'texts' / (t + '.json')).write_text(json.dumps(dict(description=(SRC / t / 'description.txt').read_text(encoding='utf8').strip(),
        is_solution=seg(text, meth['is_solution']) + ('\n' + '\n'.join(helpers) if helpers else '')), indent=1), encoding='utf8')
    man[t] = dict(source_sha256=hashlib.sha256((SRC / t / (t + '.py')).read_bytes()).hexdigest(), root_chars=len(prog), check_chars=len(seg(text, meth['is_solution'])), helpers=extra)
    print(t, man[t]['root_chars'], man[t]['check_chars'], extra)
for t in sorted(set(FIX) & set(tasks)):
    p = HERE / 'roots' / (t + '.py'); p.write_text(FIX[t](p.read_text(encoding='utf8')), encoding='utf8', newline='\n')
(HERE / 'BENCH.json').write_text(json.dumps(man, indent=1))
