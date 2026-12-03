import heapq
import json
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

FILE_LINE_RE = re.compile(
    r'^\s*задача\s+(?P<name>\S+)\s*:\s*"(?P<title>[^"]*)"\s*-\s*зависит\s+от:\s*(?P<deps>.*)$',
    re.IGNORECASE,
)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_iso_date(token: str) -> str:
    if not ISO_DATE_RE.match(token):
        raise ValueError(f"неверный формат даты '{token}', ожидается ГГГГ-ММ-ДД")
    y, m, d = map(int, token.split("-"))
    date(y, m, d)
    return token


@dataclass
class TaskNode:
    name: str
    title: str = ""
    deps: set[str] = field(default_factory=set)
    dependents: set[str] = field(default_factory=set)
    status: str = "pending"  # pending | done | failed
    deadline: Optional[str] = None


class DependencyPlanner:
    def __init__(self) -> None:
        self.tasks: dict[str, TaskNode] = {}

    def _get_task(self, name: str) -> TaskNode:
        node = self.tasks.get(name)
        if node is None:
            raise ValueError(f"задача '{name}' не найдена")
        return node

    def _find_any_cycle(self) -> Optional[list[str]]:
        # 0 = unvisited, 1 = on current DFS stack, 2 = completely visited
        state: dict[str, int] = {name: 0 for name in self.tasks}
        parent: dict[str, Optional[str]] = {}

        for start_name in sorted(self.tasks):
            if state[start_name] != 0:
                continue
            state[start_name] = 1
            parent[start_name] = None
            stack: list[tuple[str, list[str], int]] = [
                (start_name, sorted(self.tasks[start_name].deps), 0)
            ]

            while stack:
                curr, neighbors, idx = stack[-1]
                if idx < len(neighbors):
                    stack[-1] = (curr, neighbors, idx + 1)
                    nxt = neighbors[idx]
                    nxt_state = state.get(nxt, 0)
                    if nxt_state == 1:
                        chain = [nxt, curr]
                        walker = curr
                        while walker != nxt:
                            prev_node = parent.get(walker)
                            if prev_node is None:
                                break
                            chain.append(prev_node)
                            walker = prev_node
                        chain.reverse()
                        return chain
                    if nxt_state == 0:
                        state[nxt] = 1
                        parent[nxt] = curr
                        stack.append((nxt, sorted(self.tasks[nxt].deps), 0))
                else:
                    state[curr] = 2
                    stack.pop()

        return None

    def _find_path_in_deps(self, start: str, goal: str) -> Optional[list[str]]:
        if start == goal:
            return [start, goal]
        visited: set[str] = {start}
        parent: dict[str, str] = {}
        queue: deque[str] = deque([start])

        while queue:
            curr = queue.popleft()
            for dep_name in sorted(self.tasks[curr].deps):
                if dep_name == goal:
                    path = [goal, curr]
                    walker = curr
                    while walker != start:
                        walker = parent[walker]
                        path.append(walker)
                    path.reverse()
                    return path
                if dep_name not in visited:
                    visited.add(dep_name)
                    parent[dep_name] = curr
                    queue.append(dep_name)

        return None

    def _compute_blocked_set(self) -> set[str]:
        blocked: set[str] = set()
        queue: deque[str] = deque(
            name for name, node in self.tasks.items() if node.status == "failed"
        )
        while queue:
            curr = queue.popleft()
            for child in self.tasks[curr].dependents:
                if child not in blocked and self.tasks[child].status == "pending":
                    blocked.add(child)
                    queue.append(child)
        return blocked

    def compute_topological_and_stages(self) -> tuple[list[str], list[list[str]]]:
        in_degree: dict[str, int] = {
            name: len(node.deps) for name, node in self.tasks.items()
        }
        stage_num: dict[str, int] = {name: 1 for name in self.tasks}
        heap: list[str] = [name for name, deg in in_degree.items() if deg == 0]
        heapq.heapify(heap)

        topo_order: list[str] = []
        while heap:
            curr = heapq.heappop(heap)
            topo_order.append(curr)
            next_stage = stage_num[curr] + 1
            for child in self.tasks[curr].dependents:
                if next_stage > stage_num[child]:
                    stage_num[child] = next_stage
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    heapq.heappush(heap, child)

        if not topo_order:
            return [], []

        max_stage = max(stage_num.values())
        grouped: list[list[str]] = [[] for _ in range(max_stage)]
        for name in sorted(self.tasks):
            grouped[stage_num[name] - 1].append(name)

        return topo_order, grouped

    def ready_tasks(self) -> list[str]:
        result: list[str] = []
        for name, node in self.tasks.items():
            if node.status != "pending":
                continue
            if all(self.tasks[d].status == "done" for d in node.deps):
                result.append(name)
        result.sort()
        return result

    def format_task_label(self, name: str) -> str:
        title = self.tasks[name].title
        return f'{name}: "{title}"' if title else name

    def render_full_plan(self) -> str:
        topo_order, grouped_stages = self.compute_topological_and_stages()
        ready_list = self.ready_tasks()

        lines = [
            "Проверка зависимостей: циклов не обнаружено.",
            "",
            "Задачи, готовые к выполнению прямо сейчас:",
        ]
        if not ready_list:
            lines.append("  нет")
        else:
            for name in ready_list:
                lines.append(f"  \u2713 {self.format_task_label(name)}")

        lines.append("")
        lines.append("Порядок выполнения всех задач (топологическая сортировка):")
        if not topo_order:
            lines.append("  нет задач")
        else:
            for idx, name in enumerate(topo_order, start=1):
                lines.append(f"  {idx}. {self.format_task_label(name)}")

        lines.append("")
        lines.append("Параллельные потоки (что можно делать одновременно):")
        if not grouped_stages:
            lines.append("  нет задач")
        else:
            for st_idx, bucket in enumerate(grouped_stages, start=1):
                lines.append(f"  Этап {st_idx}: [{', '.join(bucket)}]")

        return "\n".join(lines)

    @classmethod
    def from_task_file(cls, path: str) -> "DependencyPlanner":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw_lines = fh.readlines()
        except OSError as err:
            raise RuntimeError(f"не удалось открыть файл '{path}': {err}") from err

        planner = cls()
        raw_deps_map: dict[str, list[str]] = {}

        for line_no, raw in enumerate(raw_lines, start=1):
            if line_no == 1 and raw.startswith("\ufeff"):
                raw = raw[1:]
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue

            match = FILE_LINE_RE.match(stripped)
            if not match:
                raise RuntimeError(f"строка {line_no}: неверный синтаксис описания задачи")

            name = match.group("name")
            title = match.group("title")
            deps_blob = match.group("deps").strip()

            if "," in name:
                raise RuntimeError(f"строка {line_no}: запятая в имени задачи '{name}'")
            if name in planner.tasks:
                raise RuntimeError(f"строка {line_no}: дубликат задачи '{name}'")

            parsed_deps: list[str] = []
            if deps_blob and deps_blob != "-":
                tokens = deps_blob.split(",")
                for tok in tokens:
                    dep_name = tok.strip()
                    if not dep_name or any(ch.isspace() for ch in dep_name):
                        raise RuntimeError(f"строка {line_no}: некорректный список зависимостей")
                    if dep_name not in parsed_deps:
                        parsed_deps.append(dep_name)

            planner.tasks[name] = TaskNode(name=name, title=title)
            raw_deps_map[name] = parsed_deps

        for name, dep_list in raw_deps_map.items():
            node = planner.tasks[name]
            for dep_name in dep_list:
                if dep_name not in planner.tasks:
                    raise RuntimeError(
                        f"задача '{name}' зависит от несуществующей задачи '{dep_name}'"
                    )
                node.deps.add(dep_name)
                planner.tasks[dep_name].dependents.add(name)

        return planner

    def execute_command(self, line: str) -> Optional[str]:
        stripped = line.strip()
        if not stripped:
            return None

        tokens = stripped.split()
        cmd = tokens[0]
        args = tokens[1:]

        if cmd == "add":
            if not args:
                raise ValueError("команда add требует имя задачи")
            name = args[0]
            if "," in name:
                raise ValueError("имя задачи не может содержать запятую")
            if name in self.tasks:
                raise ValueError(f"задача '{name}' уже существует")
            dep_names = args[1:]
            for d in dep_names:
                if d == name:
                    raise ValueError(f"циклическая зависимость: {name} \u2192 {name}")
                if d not in self.tasks:
                    raise ValueError(f"зависимость '{d}' не существует")
            node = TaskNode(name=name)
            for d in dep_names:
                node.deps.add(d)
                self.tasks[d].dependents.add(name)
            self.tasks[name] = node
            return f"Задача {name} добавлена"

        if cmd == "dep":
            if len(args) != 2:
                raise ValueError("команда dep требует два аргумента: ИМЯ ОТ_ЧЕГО")
            target, prerequisite = args
            t_node = self._get_task(target)
            p_node = self._get_task(prerequisite)
            if prerequisite in t_node.deps:
                return f"{target} зависит от {prerequisite}"
            cycle_path = self._find_path_in_deps(prerequisite, target)
            if cycle_path is not None:
                chain_str = " \u2192 ".join([target] + cycle_path)
                raise ValueError(f"циклическая зависимость: {chain_str}")
            t_node.deps.add(prerequisite)
            p_node.dependents.add(target)
            return f"{target} зависит от {prerequisite}"

        if cmd == "undep":
            if len(args) != 2:
                raise ValueError("команда undep требует два аргумента: ИМЯ ОТ_ЧЕГО")
            target, prerequisite = args
            t_node = self._get_task(target)
            p_node = self._get_task(prerequisite)
            if prerequisite not in t_node.deps:
                raise ValueError(f"задача '{target}' не зависит от '{prerequisite}'")
            t_node.deps.remove(prerequisite)
            p_node.dependents.remove(target)
            return f"{target} больше не зависит от {prerequisite}"

        if cmd == "remove":
            if len(args) not in (1, 2) or (len(args) == 2 and args[1] != "--force"):
                raise ValueError("неверный формат команды remove")
            name = args[0]
            force = len(args) == 2
            node = self._get_task(name)
            if node.dependents and not force:
                users = ", ".join(sorted(node.dependents))
                raise ValueError(f"от задачи '{name}' зависят: {users}")
            for d in list(node.deps):
                self.tasks[d].dependents.discard(name)
            for child in list(node.dependents):
                self.tasks[child].deps.discard(name)
            del self.tasks[name]
            return f"Задача {name} удалена"

        if cmd == "done":
            if len(args) != 1:
                raise ValueError("команда done требует имя задачи")
            name = args[0]
            node = self._get_task(name)
            if node.status != "pending":
                raise ValueError(f"задача '{name}' не находится в статусе ожидания")
            blocked = self._compute_blocked_set()
            if name in blocked:
                raise ValueError(f"задача '{name}' заблокирована проваленной зависимостью")
            unmet = sorted(d for d in node.deps if self.tasks[d].status != "done")
            if unmet:
                raise ValueError(f"не выполнены зависимости задачи '{name}': {', '.join(unmet)}")
            node.status = "done"
            return f"Задача {name} выполнена"

        if cmd == "fail":
            if len(args) != 1:
                raise ValueError("команда fail требует имя задачи")
            name = args[0]
            node = self._get_task(name)
            if node.status != "pending":
                raise ValueError(f"задача '{name}' не находится в статусе ожидания")
            before_blocked = self._compute_blocked_set()
            if name in before_blocked:
                raise ValueError(f"задача '{name}' уже заблокирована")
            node.status = "failed"
            after_blocked = self._compute_blocked_set()
            newly_blocked = sorted(after_blocked - before_blocked)
            if newly_blocked:
                return f"Задача {name} провалена; заблокированы: {', '.join(newly_blocked)}"
            return f"Задача {name} провалена"

        if cmd == "reset":
            if len(args) != 1:
                raise ValueError("команда reset требует имя задачи")
            name = args[0]
            node = self._get_task(name)
            if node.status != "failed":
                raise ValueError(f"задача '{name}' не была провалена")
            before_blocked = self._compute_blocked_set()
            node.status = "pending"
            after_blocked = self._compute_blocked_set()
            unblocked = sorted(before_blocked - after_blocked)
            if unblocked:
                return f"Задача {name} снова ожидает; разблокированы: {', '.join(unblocked)}"
            return f"Задача {name} снова ожидает"

        if cmd == "status":
            if len(args) != 1:
                raise ValueError("команда status требует имя задачи")
            name = args[0]
            node = self._get_task(name)
            if node.status == "done":
                label = "выполнена"
            elif node.status == "failed":
                label = "провалена"
            else:
                blocked = self._compute_blocked_set()
                label = "заблокирована" if name in blocked else "ожидает"
            return f"{name}: {label}"

        if cmd == "ready":
            if args:
                raise ValueError("команда ready не принимает аргументов")
            ready_list = self.ready_tasks()
            if not ready_list:
                return "Готовы к выполнению: нет"
            return f"Готовы к выполнению: {', '.join(ready_list)}"

        if cmd == "order":
            if args:
                raise ValueError("команда order не принимает аргументов")
            topo_order, _ = self.compute_topological_and_stages()
            if not topo_order:
                return "Порядок: нет задач"
            return f"Порядок: {', '.join(topo_order)}"

        if cmd == "stages":
            if args:
                raise ValueError("команда stages не принимает аргументов")
            _, grouped_stages = self.compute_topological_and_stages()
            if not grouped_stages:
                return "нет задач"
            return "\n".join(
                f"Этап {idx}: [{', '.join(bucket)}]"
                for idx, bucket in enumerate(grouped_stages, start=1)
            )

        if cmd == "plan":
            if args:
                raise ValueError("команда plan не принимает аргументов")
            return self.render_full_plan()

        if cmd == "deadline":
            if len(args) != 2:
                raise ValueError("команда deadline требует имя задачи и дату ГГГГ-ММ-ДД")
            name, raw_date = args
            node = self._get_task(name)
            valid_date = _parse_iso_date(raw_date)
            node.deadline = valid_date
            return f"Задача {name}: дедлайн {valid_date}"

        if cmd == "overdue":
            if len(args) != 1:
                raise ValueError("команда overdue требует дату ГГГГ-ММ-ДД")
            cutoff = _parse_iso_date(args[0])
            late = sorted(
                name
                for name, node in self.tasks.items()
                if node.status != "done" and node.deadline is not None and node.deadline < cutoff
            )
            if not late:
                return "Просрочены: нет"
            return f"Просрочены: {', '.join(late)}"

        if cmd == "save":
            if len(args) != 1:
                raise ValueError("команда save требует имя файла")
            file_path = args[0]
            payload = {
                "tasks": [
                    {
                        "name": name,
                        "title": node.title,
                        "deps": sorted(node.deps),
                        "status": node.status,
                        "deadline": node.deadline,
                    }
                    for name, node in sorted(self.tasks.items())
                ]
            }
            try:
                with open(file_path, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False, indent=2)
            except OSError as err:
                raise ValueError(f"не удалось сохранить в '{file_path}': {err}") from err
            return f"Сохранено в {file_path}"

        if cmd == "load":
            if len(args) != 1:
                raise ValueError("команда load требует имя файла")
            file_path = args[0]
            try:
                with open(file_path, "r", encoding="utf-8") as fh:
                    raw_data = json.load(fh)
            except (OSError, json.JSONDecodeError, UnicodeDecodeError) as err:
                raise ValueError(f"не удалось загрузить '{file_path}': {err}") from err

            if not isinstance(raw_data, dict) or not isinstance(raw_data.get("tasks"), list):
                raise ValueError("некорректная структура JSON-файла")

            restored = DependencyPlanner()
            pending_deps: dict[str, list[str]] = {}
            for entry in raw_data["tasks"]:
                if not isinstance(entry, dict):
                    raise ValueError("некорректная запись задачи в JSON")
                t_name = entry.get("name")
                t_title = entry.get("title", "")
                t_deps = entry.get("deps", [])
                t_status = entry.get("status", "pending")
                t_deadline = entry.get("deadline")
                if (
                    not isinstance(t_name, str)
                    or not t_name
                    or t_name in restored.tasks
                    or not isinstance(t_title, str)
                    or not isinstance(t_deps, list)
                    or t_status not in ("pending", "done", "failed")
                    or (t_deadline is not None and not isinstance(t_deadline, str))
                ):
                    raise ValueError("повреждённые поля задачи в JSON")
                if t_deadline is not None:
                    _parse_iso_date(t_deadline)
                restored.tasks[t_name] = TaskNode(
                    name=t_name,
                    title=t_title,
                    status=t_status,
                    deadline=t_deadline,
                )
                pending_deps[t_name] = list(t_deps)

            for t_name, d_list in pending_deps.items():
                for d_name in d_list:
                    if not isinstance(d_name, str) or d_name not in restored.tasks:
                        raise ValueError("ссылка на несуществующую задачу в JSON")
                    restored.tasks[t_name].deps.add(d_name)
                    restored.tasks[d_name].dependents.add(t_name)

            if restored._find_any_cycle() is not None:
                raise ValueError("в загружаемом файле обнаружен цикл")

            self.tasks = restored.tasks
            return f"Загружено задач: {len(self.tasks)}"

        raise ValueError(f"неизвестная команда '{cmd}'")


def main(argv: list[str] | None = None) -> int:
    cli_args = sys.argv[1:] if argv is None else argv
    if len(cli_args) > 1:
        print("Ошибка: ожидается не более одного аргумента — файла задач", file=sys.stderr)
        return 2

    if len(cli_args) == 1:
        try:
            planner = DependencyPlanner.from_task_file(cli_args[0])
        except RuntimeError as err:
            print(f"Ошибка: {err}", file=sys.stderr)
            return 1

        cycle = planner._find_any_cycle()
        if cycle is not None:
            print("ОШИБКА: обнаружена циклическая зависимость!")
            print(f"Цепочка: {' \u2192 '.join(cycle)}")
            print("Невозможно определить порядок выполнения.")
            return 1

        print(planner.render_full_plan())
        return 0

    planner = DependencyPlanner()
    for line_no, raw_line in enumerate(sys.stdin, start=1):
        if line_no == 1 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]
        if not raw_line.strip():
            continue
        try:
            reply = planner.execute_command(raw_line)
            if reply is not None:
                print(reply)
        except ValueError as err:
            print(f"ОШИБКА: {err}")

    return 0


if __name__ == "__main__":
    sys.exit(main())