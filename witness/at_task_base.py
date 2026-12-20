"""Stand-in for AlgoTuneTasks/base.py: the registry and the Task constructor only. The official base module also pulls in
the whole AlgoTuner harness (datasets, agents, SLURM), none of which a task's generate_problem/solve/is_solution uses."""
from typing import Any

TASK_REGISTRY = {}


def register_task(name):
    def decorator(cls):
        TASK_REGISTRY[name] = cls
        return cls
    return decorator


class Task:
    def __init__(self, n=None, dataset_size=None, target_time_ms=None, data_dir=None, **kwargs):
        self.task_name = self.__class__.__name__
        self.k = None
        self.oracle = self.solve
        self.n, self.dataset_size, self.target_time_ms, self.data_dir = n, dataset_size, target_time_ms, data_dir

    def generate_problem(self, n: int, random_seed: int = 1) -> Any:
        raise NotImplementedError

    def solve(self, problem) -> Any:
        raise NotImplementedError

    def is_solution(self, problem, solution) -> bool:
        raise NotImplementedError
