from __future__ import annotations

import heapq
import json
import os
import re
import sys
from datetime import date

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

    def is_blocked(self, name: str) -> bool:
        if self.status.get(name) != "pending":
            return False
        seen: set[str] = set()
        stack: list[str] = list(self.deps.get(name, ()))
        while stack:
            curr = stack.pop()
            if self.status.get(curr) == "failed":
                return True
            if curr not in seen:
                seen.add(curr)
                stack.extend(self.deps.get(curr, ()))
        return False

    def effective_status_ru(self, name: str) -> str:
        st = self.status.get(name, "pending")
        if st == "done":
            return "выполнена"
        if st == "failed":
            return "провалена"
        if self.is_blocked(name):
            return "заблокирована"
        return "ожидает"

    def is_ready(self, name: str) -> bool:
        if self.status.get(name) != "pending":
            return False
        if self.is_blocked(name):
            return False
        for dep in self.deps.get(name, ()):
            if self.status.get(dep) != "done":
                return False
        return True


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
                if (
                    not dep_name
                    or dep_name == "-"
                    or any(ch.isspace() for ch in dep_name)
                ):
                    raise ValueError(
                        f"Ошибка: строка {line_num}: некорректная зависимость"
                    )
                if dep_name not in seen_local:
                    seen_local.add(dep_name)
                    parsed_deps.append(dep_name)

        graph.deps[name] = []
        graph.titles[name] = title
        graph.status[name] = "pending"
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


def find_path(deps: dict[str, list[str]], start: str, goal: str) -> list[str] | None:
    visited: set[str] = {start}
    parent: dict[str, str | None] = {start: None}
    stack: list[str] = [start]

    while stack:
        curr = stack.pop()
        if curr == goal:
            chain: list[str] = []
            node: str | None = goal
            while node is not None:
                chain.append(node)
                node = parent[node]
            chain.reverse()
            return chain
        for nxt in deps.get(curr, ()):
            if nxt not in visited:
                visited.add(nxt)
                parent[nxt] = curr
                stack.append(nxt)
    return None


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
def parse_iso_date(raw_date: str) -> date | None:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", raw_date):
        return None
    try:
        return date.fromisoformat(raw_date)
    except ValueError:
        return None


def validate_task_name(name: str) -> bool:
    if not name or "," in name or any(ch.isspace() for ch in name):
        return False
    return True


def handle_dialog_command(graph: TaskGraph, raw_line: str) -> str:
    tokens = raw_line.split()
    if not tokens:
        return ""
    iter_tok = iter(tokens)
    cmd = next(iter_tok)
    rest = list(iter_tok)

    if cmd == "add":
        if not rest:
            return "ОШИБКА: не указано имя задачи"
        iter_r = iter(rest)
        name = next(iter_r)
        dep_args = list(iter_r)
        if not validate_task_name(name):
            return f"ОШИБКА: некорректное имя задачи '{name}'"
        if graph.has_task(name):
            return f"ОШИБКА: задача {name} уже существует"

        unique_deps: list[str] = []
        seen_d: set[str] = set()
        for d in dep_args:
            if d == name:
                return f"ОШИБКА: циклическая зависимость: {name} -> {name}"
            if not graph.has_task(d):
                return f"ОШИБКА: неизвестная зависимость '{d}'"
            if d not in seen_d:
                seen_d.add(d)
                unique_deps.append(d)

        graph.deps[name] = unique_deps
        graph.titles[name] = ""
        graph.status[name] = "pending"
        return f"Задача {name} добавлена"

    if cmd == "dep":
        if len(rest) != 2:
            return "ОШИБКА: ожидается формат: dep ИМЯ ОТ_ЧЕГО"
        iter_r = iter(rest)
        a = next(iter_r)
        b = next(iter_r)
        if not graph.has_task(a):
            return f"ОШИБКА: задача '{a}' не найдена"
        if not graph.has_task(b):
            return f"ОШИБКА: задача '{b}' не найдена"
        if a == b:
            return f"ОШИБКА: циклическая зависимость: {a} -> {a}"
        if b in graph.deps[a]:
            return f"{a} зависит от {b}"
        path_b_to_a = find_path(graph.deps, b, a)
        if path_b_to_a is not None:
            cycle_str = " -> ".join([a] + path_b_to_a)
            return f"ОШИБКА: циклическая зависимость: {cycle_str}"
        graph.deps[a].append(b)
        return f"{a} зависит от {b}"

    if cmd == "undep":
        if len(rest) != 2:
            return "ОШИБКА: ожидается формат: undep ИМЯ ОТ_ЧЕГО"
        iter_r = iter(rest)
        a = next(iter_r)
        b = next(iter_r)
        if not graph.has_task(a):
            return f"ОШИБКА: задача '{a}' не найдена"
        if not graph.has_task(b):
            return f"ОШИБКА: задача '{b}' не найдена"
        if b not in graph.deps[a]:
            return f"ОШИБКА: задача {a} не зависит от {b}"
        graph.deps[a] = [d for d in graph.deps[a] if d != b]
        return f"{a} больше не зависит от {b}"

    if cmd == "remove":
        if len(rest) not in (1, 2):
            return "ОШИБКА: ожидается формат: remove ИМЯ [--force]"
        iter_r = iter(rest)
        name = next(iter_r)
        flag = next(iter_r, None)
        if flag is not None and flag != "--force":
            return f"ОШИБКА: неизвестный флаг '{flag}'"
        force = flag == "--force"
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"

        dependents = sorted(
            t for t, dep_list in graph.deps.items() if t != name and name in dep_list
        )
        if dependents and not force:
            users_str = ", ".join(dependents)
            return f"ОШИБКА: от {name} зависят задачи: {users_str}"

        del graph.deps[name]
        graph.titles.pop(name, None)
        graph.status.pop(name, None)
        graph.deadlines.pop(name, None)
        for t in graph.deps:
            graph.deps[t] = [d for d in graph.deps[t] if d != name]
        return f"Задача {name} удалена"

    if cmd == "done":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: done ИМЯ"
        name = next(iter(rest))
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"
        if graph.status.get(name) != "pending":
            return f"ОШИБКА: задача {name} не находится в ожидании"
        if graph.is_blocked(name):
            return f"ОШИБКА: задача {name} заблокирована"
        unmet = [d for d in graph.deps[name] if graph.status.get(d) != "done"]
        if unmet:
            return f"ОШИБКА: не выполнены зависимости для {name}"
        graph.status[name] = "done"
        return f"Задача {name} выполнена"

    if cmd == "fail":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: fail ИМЯ"
        name = next(iter(rest))
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"
        if graph.status.get(name) != "pending" or graph.is_blocked(name):
            return f"ОШИБКА: нельзя провалить задачу {name}"

        before_blocked = {t for t in graph.deps if graph.is_blocked(t)}
        graph.status[name] = "failed"
        after_blocked = {t for t in graph.deps if graph.is_blocked(t)}
        newly_blocked = sorted(after_blocked - before_blocked)
        if newly_blocked:
            return f"Задача {name} провалена; заблокированы: {', '.join(newly_blocked)}"
        return f"Задача {name} провалена"

    if cmd == "reset":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: reset ИМЯ"
        name = next(iter(rest))
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"
        if graph.status.get(name) != "failed":
            return f"ОШИБКА: задача {name} не провалена"

        before_blocked = {t for t in graph.deps if graph.is_blocked(t)}
        graph.status[name] = "pending"
        after_blocked = {t for t in graph.deps if graph.is_blocked(t)}
        unblocked = sorted(before_blocked - after_blocked)
        if unblocked:
            return f"Задача {name} снова ожидает; разблокированы: {', '.join(unblocked)}"
        return f"Задача {name} снова ожидает"

    if cmd == "status":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: status ИМЯ"
        name = next(iter(rest))
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"
        return f"{name}: {graph.effective_status_ru(name)}"

    if cmd == "ready":
        if rest:
            return "ОШИБКА: команда ready не принимает аргументов"
        ready_list = sorted(t for t in graph.deps if graph.is_ready(t))
        if not ready_list:
            return "Готовы к выполнению: нет"
        return f"Готовы к выполнению: {', '.join(ready_list)}"

    if cmd == "order":
        if rest:
            return "ОШИБКА: команда order не принимает аргументов"
        topo_order, _ = compute_order_and_stages(graph.deps)
        if not topo_order:
            return "Порядок: нет задач"
        return f"Порядок: {', '.join(topo_order)}"

    if cmd == "stages":
        if rest:
            return "ОШИБКА: команда stages не принимает аргументов"
        _, stages = compute_order_and_stages(graph.deps)
        if not stages:
            return "Этапы: нет задач"
        parts = [
            f"Этап {idx}: [{', '.join(st_tasks)}]"
            for idx, st_tasks in enumerate(stages, start=1)
        ]
        return "Этапы: " + "; ".join(parts)

    if cmd == "plan":
        if rest:
            return "ОШИБКА: команда plan не принимает аргументов"
        return build_plan_report(graph)

    if cmd == "deadline":
        if len(rest) != 2:
            return "ОШИБКА: ожидается формат: deadline ИМЯ ГГГГ-ММ-ДД"
        iter_r = iter(rest)
        name = next(iter_r)
        raw_d = next(iter_r)
        if not graph.has_task(name):
            return f"ОШИБКА: задача '{name}' не найдена"
        if parse_iso_date(raw_d) is None:
            return f"ОШИБКА: некорректная дата '{raw_d}'"
        graph.deadlines[name] = raw_d
        return f"Задача {name}: дедлайн {raw_d}"

    if cmd == "overdue":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: overdue ГГГГ-ММ-ДД"
        raw_d = next(iter(rest))
        cur_date = parse_iso_date(raw_d)
        if cur_date is None:
            return f"ОШИБКА: некорректная дата '{raw_d}'"
        overdue_tasks: list[str] = []
        for t, d_str in graph.deadlines.items():
            if graph.status.get(t) != "done":
                d_obj = parse_iso_date(d_str)
                if d_obj is not None and d_obj < cur_date:
                    overdue_tasks.append(t)
        overdue_tasks.sort()
        if not overdue_tasks:
            return "Просрочены: нет"
        return f"Просрочены: {', '.join(overdue_tasks)}"
    if cmd == "save":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: save ФАЙЛ"
        filepath = next(iter(rest))
        payload = {
            "deps": graph.deps,
            "titles": graph.titles,
            "status": graph.status,
            "deadlines": graph.deadlines,
        }
        try:
            with open(filepath, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            return f"ОШИБКА: не удалось сохранить файл: {exc}"
        return f"Сохранено в {filepath}"

    if cmd == "load":
        if len(rest) != 1:
            return "ОШИБКА: ожидается формат: load ФАЙЛ"
        filepath = next(iter(rest))
        try:
            with open(filepath, "r", encoding="utf-8-sig") as fh:
                payload = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            return f"ОШИБКА: не удалось загрузить файл: {exc}"

        if not isinstance(payload, dict) or "deps" not in payload:
            return "ОШИБКА: некорректный формат файла состояния"

        raw_deps = payload.get("deps")
        raw_titles = payload.get("titles", {})
        raw_status = payload.get("status", {})
        raw_deadlines = payload.get("deadlines", {})
        if not isinstance(raw_deps, dict):
            return "ОШИБКА: некорректные данные зависимостей"

        new_deps: dict[str, list[str]] = {}
        for k, v in raw_deps.items():
            if not isinstance(k, str) or not isinstance(v, list):
                return "ОШИБКА: некорректная структура графа"
            new_deps[k] = [str(item) for item in v]

        for k, v_list in new_deps.items():
            for dep in v_list:
                if dep not in new_deps:
                    return f"ОШИБКА: неизвестная зависимость '{dep}'"

        if find_cycle(new_deps) is not None:
            return "ОШИБКА: в загружаемом файле обнаружен цикл"

        new_graph = TaskGraph()
        new_graph.deps = new_deps
        for k in new_deps:
            new_graph.titles[k] = str(raw_titles.get(k, ""))
            st = str(raw_status.get(k, "pending"))
            new_graph.status[k] = st if st in ("pending", "done", "failed") else "pending"
            if k in raw_deadlines and raw_deadlines[k]:
                new_graph.deadlines[k] = str(raw_deadlines[k])

        graph.deps = new_graph.deps
        graph.titles = new_graph.titles
        graph.status = new_graph.status
        graph.deadlines = new_graph.deadlines
        return f"Загружено задач: {len(graph.deps)}"

    return f"ОШИБКА: неизвестная команда '{cmd}'"


def run_dialog() -> int:
    graph = TaskGraph()
    raw_input = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
    for raw_line in raw_input.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        reply = handle_dialog_command(graph, stripped)
        if reply:
            print(reply)
    return 0


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    if not argv:
        return run_dialog()

    if len(argv) != 1:
        sys.stderr.write("Ошибка: ожидается один аргумент — путь к файлу задач.\n")
        return 2

    filepath = next(iter(argv))
    if not os.path.exists(filepath):
        sys.stderr.write(f"Ошибка: файл не найден: {filepath}\n")
        return 1
    if os.path.isdir(filepath):
        sys.stderr.write(f"Ошибка: путь является каталогом: {filepath}\n")
        return 1

    try:
        with open(filepath, "r", encoding="utf-8-sig") as fh:
            content = fh.read()
    except OSError as exc:
        sys.stderr.write(f"Ошибка: не удалось прочитать файл: {exc}\n")
        return 1

    try:
        graph = parse_tasks_text(content)
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1

    cycle = find_cycle(graph.deps)
    if cycle is not None:
        print("ОШИБКА: обнаружена циклическая зависимость!")
        print(f"Цепочка: {' -> '.join(cycle)}")
        print("Невозможно определить порядок выполнения.")
        return 1

    print(build_plan_report(graph))
    return 0


if __name__ == "__main__":
    sys.exit(main())
