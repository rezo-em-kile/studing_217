from __future__ import annotations

import heapq
import os
import re
import shlex
import sys
from collections import deque
from datetime import datetime

LINE_RE = re.compile(
    r'^\s*задача\s+(\S+)\s*:\s*"([^"]*)"\s+-\s+зависит\s+от\s*:\s*(.*)$',
    re.IGNORECASE,
)


class TaskGraph:
    def __init__(self) -> None:
        self.deps: dict[str, list[str]] = {}
        self.titles: dict[str, str] = {}
        self.status: dict[str, str] = {}
        self.deadlines: dict[str, str] = {}

    def has_task(self, name: str) -> bool:
        return name in self.deps

    def add_task(
        self, name: str, title: str = "", dep_list: list[str] | None = None
    ) -> None:
        self.deps[name] = list(dep_list) if dep_list else []
        self.titles[name] = title
        self.status[name] = "pending"


def parse_tasks_text(text: str) -> TaskGraph:
    graph = TaskGraph()
    raw_deps: dict[str, tuple[int, list[str]]] = {}

    for line_num, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        match = LINE_RE.match(stripped)
        if not match:
            raise ValueError(f"Ошибка: строка {line_num}: неверный синтаксис")

        name, title, deps_part = match.groups()
        if not name or ":" in name or "," in name:
            raise ValueError(f"Ошибка: строка {line_num}: неверное имя задачи")

        if graph.has_task(name):
            raise ValueError(
                f"Ошибка: строка {line_num}: дублирующееся имя задачи '{name}'"
            )

        deps_clean = deps_part.strip()
        parsed_deps: list[str] = []
        if deps_clean != "-":
            if not deps_clean:
                raise ValueError(
                    f"Ошибка: строка {line_num}: пустой список зависимостей"
                )
            items = deps_clean.split(",")
            seen_local: set[str] = set()
            for item in items:
                dep_name = item.strip()
                if not dep_name or dep_name == "-" or any(ch.isspace() for ch in dep_name):
                    raise ValueError(
                        f"Ошибка: строка {line_num}: некорректная зависимость"
                    )
                if dep_name not in seen_local:
                    seen_local.add(dep_name)
                    parsed_deps.append(dep_name)

        graph.add_task(name, title, [])
        raw_deps[name] = (line_num, parsed_deps)

    for task_name, (line_num, dep_list) in raw_deps.items():
        for dep_name in dep_list:
            if not graph.has_task(dep_name):
                raise ValueError(
                    f"Ошибка: строка {line_num}: задача '{task_name}' "
                    f"зависит от несуществующей задачи '{dep_name}'"
                )
        graph.deps[task_name] = dep_list

    return graph
def find_cycle(deps: dict[str, list[str]]) -> list[str] | None:
    color: dict[str, int] = {}
    for start_node in sorted(deps):
        if color.get(start_node, 0) != 0:
            continue
        stack: list[tuple[str, int]] = [(start_node, 0)]
        path: list[str] = []
        pos_in_path: dict[str, int] = {}

        while stack:
            node, idx = stack.pop()
            if idx == 0:
                color[node] = 1
                pos_in_path[node] = len(path)
                path.append(node)

            neighbors = deps.get(node, ())
            if idx < len(neighbors):
                stack.append((node, idx + 1))
                nxt = neighbors[idx]
                nxt_color = color.get(nxt, 0)
                if nxt_color == 1:
                    start_idx = pos_in_path[nxt]
                    return path[start_idx:] + [nxt]
                if nxt_color == 0:
                    stack.append((nxt, 0))
            else:
                color[node] = 2
                path.pop()
                del pos_in_path[node]
    return None


def reaches(deps: dict[str, list[str]], start: str, goal: str) -> bool:
    seen: set[str] = set()
    stack: list[str] = [start]
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(deps.get(node, ()))
    return False


def compute_order_and_stages(
    deps: dict[str, list[str]],
) -> tuple[list[str], list[list[str]]]:
    in_degree: dict[str, int] = {t: 0 for t in deps}
    dependents: dict[str, list[str]] = {t: [] for t in deps}

    for task, dep_list in deps.items():
        in_degree[task] = len(dep_list)
        for dep in dep_list:
            dependents[dep].append(task)

    heap: list[str] = [t for t, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)

    topo_order: list[str] = []
    stage_num: dict[str, int] = {}

    while heap:
        curr = heapq.heappop(heap)
        topo_order.append(curr)

        max_dep_stage = 0
        for dep in deps.get(curr, ()):
            d_stage = stage_num.get(dep, 1)
            if d_stage > max_dep_stage:
                max_dep_stage = d_stage
        stage_num[curr] = max_dep_stage + 1

        for nxt in dependents[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(heap, nxt)

    max_stage = max(stage_num.values(), default=0)
    stages: list[list[str]] = [[] for _ in range(max_stage)]
    for task in sorted(topo_order):
        st_idx = stage_num[task] - 1
        stages[st_idx].append(task)

    return topo_order, stages


def format_task_label(task: str, titles: dict[str, str]) -> str:
    title = titles.get(task, "")
    if title:
        return f'{task}: "{title}"'
    return task


def build_plan_report(graph: TaskGraph) -> str:
    lines: list[str] = ["Проверка зависимостей: циклов не обнаружено.", ""]

    ready_tasks = sorted(
        t for t, dep_list in graph.deps.items() if not dep_list
    )
    lines.append("Задачи, готовые к выполнению прямо сейчас:")
    if not ready_tasks:
        lines.append("  нет")
    else:
        for t in ready_tasks:
            lines.append(f"  ✓ {format_task_label(t, graph.titles)}")

    topo_order, stages = compute_order_and_stages(graph.deps)

    lines.append("")
    lines.append("Порядок выполнения всех задач (топологическая сортировка):")
    if not topo_order:
        lines.append("  нет задач")
    else:
        for idx, t in enumerate(topo_order, start=1):
            lines.append(f"  {idx}. {format_task_label(t, graph.titles)}")

    lines.append("")
    lines.append("Параллельные потоки (что можно делать одновременно):")
    if not stages:
        lines.append("  нет задач")
    else:
        for idx, stage_tasks in enumerate(stages, start=1):
            joined = ", ".join(stage_tasks)
            lines.append(f"  Этап {idx}: [{joined}]")

    return "\n".join(lines)
