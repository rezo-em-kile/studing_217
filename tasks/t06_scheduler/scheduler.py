from collections import deque
from datetime import datetime
import heapq
import json
import os
import re
import sys

TASK_LINE_RE = re.compile(
    r"^\s*задача\s+([^\s,:]+)\s*:\s*\"([^\"]*)\"\s*-\s*зависит\s+от\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)


class Task:
    __slots__ = ("name", "title", "deps", "rdeps", "status", "deadline")

    def __init__(self, name: str, title: str = ""):
        self.name = name
        self.title = title
        self.deps = set()
        self.rdeps = set()
        self.status = "waiting"
        self.deadline = None


class Scheduler:
    def __init__(self):
        self.tasks: dict[str, Task] = {}

    def format_task_label(self, name: str) -> str:
        t = self.tasks[name]
        return f'{name}: "{t.title}"' if t.title else name

    def get_blocked_set(self) -> set[str]:
        blocked = set()
        queue = deque()
        for name, t in self.tasks.items():
            if t.status == "failed":
                for nxt in t.rdeps:
                    nxt_task = self.tasks[nxt]
                    if nxt_task.status == "waiting" and nxt not in blocked:
                        blocked.add(nxt)
                        queue.append(nxt)
        while queue:
            cur = queue.popleft()
            for nxt in self.tasks[cur].rdeps:
                nxt_task = self.tasks[nxt]
                if nxt_task.status == "waiting" and nxt not in blocked:
                    blocked.add(nxt)
                    queue.append(nxt)
        return blocked

    def get_effective_status(
        self, name: str, blocked_set: set[str] | None = None
    ) -> str:
        t = self.tasks[name]
        if t.status == "done":
            return "выполнена"
        if t.status == "failed":
            return "провалена"
        if blocked_set is None:
            blocked_set = self.get_blocked_set()
        if name in blocked_set:
            return "заблокирована"
        return "ожидает"

    def find_path(self, start: str, target: str) -> list[str] | None:
        if start == target:
            return [start, target]
        visited = {start}
        stack = [(start, iter(sorted(self.tasks[start].deps)))]
        path = [start]
        while stack:
            node, it = stack[-1]
            try:
                nxt = next(it)
                if nxt == target:
                    return path + [target]
                if nxt not in visited and nxt in self.tasks:
                    visited.add(nxt)
                    path.append(nxt)
                    stack.append((nxt, iter(sorted(self.tasks[nxt].deps))))
            except StopIteration:
                stack.pop()
                path.pop()
        return None

    def find_any_cycle(self) -> list[str] | None:
        state = {name: 0 for name in self.tasks}
        for start in sorted(self.tasks):
            if state[start] != 0:
                continue
            state[start] = 1
            path = [start]
            stack = [(start, iter(sorted(self.tasks[start].deps)))]
            while stack:
                node, it = stack[-1]
                try:
                    nxt = next(it)
                    if nxt not in self.tasks:
                        continue
                    st = state[nxt]
                    if st == 1:
                        idx = path.index(nxt)
                        return path[idx:] + [nxt]
                    if st == 0:
                        state[nxt] = 1
                        path.append(nxt)
                        stack.append((nxt, iter(sorted(self.tasks[nxt].deps))))
                except StopIteration:
                    state[node] = 2
                    stack.pop()
                    path.pop()
        return None

    def compute_ready(self) -> list[str]:
        blocked = self.get_blocked_set()
        ready = []
        for name, t in self.tasks.items():
            if t.status != "waiting" or name in blocked:
                continue
            if all(self.tasks[d].status == "done" for d in t.deps):
                ready.append(name)
        ready.sort()
        return ready

    def compute_order_and_stages(self) -> tuple[list[str], list[list[str]]] | None:
        in_deg = {name: len(t.deps) for name, t in self.tasks.items()}
        heap = [name for name, deg in in_deg.items() if deg == 0]
        heapq.heapify(heap)

        order = []
        stage_num = {name: 1 for name in self.tasks}

        while heap:
            u = heapq.heappop(heap)
            order.append(u)
            u_stage = stage_num[u]
            for v in self.tasks[u].rdeps:
                if u_stage + 1 > stage_num[v]:
                    stage_num[v] = u_stage + 1
                in_deg[v] -= 1
                if in_deg[v] == 0:
                    heapq.heappush(heap, v)

        if len(order) != len(self.tasks):
            return None

        if not order:
            return [], []

        max_stage = max(stage_num.values())
        stages: list[list[str]] = [[] for _ in range(max_stage)]
        for name in sorted(self.tasks):
            stages[stage_num[name] - 1].append(name)

        return order, stages

    def format_plan(self) -> tuple[bool, str]:
        cycle = self.find_any_cycle()
        if cycle is not None:
            chain = " → ".join(cycle)
            out = (
                f"ОШИБКА: обнаружена циклическая зависимость!\n"
                f"Цепочка: {chain}\n"
                f"Невозможно определить порядок выполнения."
            )
            return False, out

        res = self.compute_order_and_stages()
        assert res is not None
        order, stages = res
        ready = self.compute_ready()

        lines = ["Проверка зависимостей: циклов не обнаружено.", ""]
        lines.append("Задачи, готовые к выполнению прямо сейчас:")
        if not ready:
            lines.append("  нет")
        else:
            for name in ready:
                lines.append(f"  ✓ {self.format_task_label(name)}")

        lines.append("")
        lines.append("Порядок выполнения всех задач (топологическая сортировка):")
        if not order:
            lines.append("  нет задач")
        else:
            for idx, name in enumerate(order, start=1):
                lines.append(f"  {idx}. {self.format_task_label(name)}")

        lines.append("")
        lines.append("Параллельные потоки (что можно делать одновременно):")
        if not stages:
            lines.append("  нет задач")
        else:
            for idx, st_tasks in enumerate(stages, start=1):
                lines.append(f"  Этап {idx}: [{', '.join(st_tasks)}]")

        return True, "\n".join(lines)

    


    
