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

    def load_tasks_file(self, filepath: str) -> str | None:
        if not os.path.isfile(filepath):
            return f"Ошибка: файл '{filepath}' не найден"
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                raw_lines = f.readlines()
        except OSError as e:
            return f"Ошибка: не удалось прочитать файл '{filepath}': {e}"

        parsed_entries = []
        seen_names = set()

        for line_no, raw in enumerate(raw_lines, start=1):
            stripped = raw.lstrip("\ufeff").strip()
            if not stripped or stripped.startswith("#"):
                continue
            m = TASK_LINE_RE.match(stripped)
            if not m:
                return f"Ошибка: строка {line_no}: неверный формат"
            name = m.group(1)
            title = m.group(2)
            deps_raw = m.group(3)

            if name in seen_names:
                return f"Ошибка: строка {line_no}: дублирование задачи {name}"
            seen_names.add(name)

            if deps_raw == "-" or deps_raw == "":
                deps_list = []
            else:
                parts = [p.strip() for p in deps_raw.split(",")]
                if any(not p or (" " in p) or ("\t" in p) for p in parts):
                    return f"Ошибка: строка {line_no}: неверный список зависимостей"
                deps_list = parts

            parsed_entries.append((name, title, deps_list))

        for name, _, deps_list in parsed_entries:
            for dep in deps_list:
                if dep not in seen_names:
                    return (
                        f"Ошибка: задача {name} зависит от несуществующей задачи {dep}"
                    )

        self.tasks.clear()
        for name, title, _ in parsed_entries:
            self.tasks[name] = Task(name, title)

        for name, _, deps_list in parsed_entries:
            t = self.tasks[name]
            for dep in deps_list:
                if dep not in t.deps:
                    t.deps.add(dep)
                    self.tasks[dep].rdeps.add(name)

        return None

    def cmd_add(self, args: list[str]) -> str:
        if len(args) < 1:
            return "ОШИБКА: не указано имя задачи"
        name = args[0]
        if "," in name:
            return f"ОШИБКА: недопустимое имя задачи {name}"
        if name in self.tasks:
            return f"ОШИБКА: задача {name} уже существует"

        deps = []
        seen_deps = set()
        for d in args[1:]:
            if d == name:
                return f"ОШИБКА: циклическая зависимость: {name} → {name}"
            if d not in self.tasks:
                return f"ОШИБКА: задача {d} не найдена"
            if d not in seen_deps:
                seen_deps.add(d)
                deps.append(d)

        t = Task(name, "")
        self.tasks[name] = t
        for d in deps:
            t.deps.add(d)
            self.tasks[d].rdeps.add(name)
        return f"Задача {name} добавлена"

    def cmd_dep(self, args: list[str]) -> str:
        if len(args) != 2:
            return "ОШИБКА: команда dep требует 2 аргумента: ИМЯ ОТ_ЧЕГО"
        name, dep = args[0], args[1]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        if dep not in self.tasks:
            return f"ОШИБКА: задача {dep} не найдена"
        if dep in self.tasks[name].deps:
            return f"{name} зависит от {dep}"

        path = self.find_path(dep, name)
        if path is not None:
            chain = " → ".join([name] + path)
            return f"ОШИБКА: циклическая зависимость: {chain}"

        self.tasks[name].deps.add(dep)
        self.tasks[dep].rdeps.add(name)
        return f"{name} зависит от {dep}"

    def cmd_undep(self, args: list[str]) -> str:
        if len(args) != 2:
            return "ОШИБКА: команда undep требует 2 аргумента: ИМЯ ОТ_ЧЕГО"
        name, dep = args[0], args[1]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        if dep not in self.tasks:
            return f"ОШИБКА: задача {dep} не найдена"
        if dep not in self.tasks[name].deps:
            return f"ОШИБКА: задача {name} не зависит от {dep}"

        self.tasks[name].deps.remove(dep)
        self.tasks[dep].rdeps.discard(name)
        return f"{name} больше не зависит от {dep}"

    def cmd_remove(self, args: list[str]) -> str:
        if len(args) not in (1, 2) or (len(args) == 2 and args[1] != "--force"):
            return "ОШИБКА: неверный формат команды remove"
        name = args[0]
        force = len(args) == 2
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"

        dependents = sorted(self.tasks[name].rdeps)
        if dependents and not force:
            return f"ОШИБКА: нельзя удалить задачу {name}, от неё зависят: {', '.join(dependents)}"

        for dep_on_me in dependents:
            self.tasks[dep_on_me].deps.discard(name)
        for my_dep in list(self.tasks[name].deps):
            self.tasks[my_dep].rdeps.discard(name)

        del self.tasks[name]
        return f"Задача {name} удалена"

    def cmd_done(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда done требует 1 аргумент"
        name = args[0]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        t = self.tasks[name]
        if t.status != "waiting":
            return f"ОШИБКА: задача {name} не находится в статусе ожидания"

        unmet = sorted(d for d in t.deps if self.tasks[d].status != "done")
        if unmet:
            return f"ОШИБКА: не выполнены зависимости задачи {name}: {', '.join(unmet)}"

        t.status = "done"
        return f"Задача {name} выполнена"

    def cmd_fail(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда fail требует 1 аргумент"
        name = args[0]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        t = self.tasks[name]
        if t.status != "waiting":
            return f"ОШИБКА: задача {name} не находится в статусе ожидания"

        blocked_before = self.get_blocked_set()
        if name in blocked_before:
            return f"ОШИБКА: задача {name} уже заблокирована"

        t.status = "failed"
        blocked_after = self.get_blocked_set()
        newly_blocked = sorted(blocked_after - blocked_before)

        if newly_blocked:
            return f"Задача {name} провалена; заблокированы: {', '.join(newly_blocked)}"
        return f"Задача {name} провалена"

    def cmd_reset(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда reset требует 1 аргумент"
        name = args[0]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        t = self.tasks[name]
        if t.status != "failed":
            return f"ОШИБКА: задача {name} не провалена"

        blocked_before = self.get_blocked_set()
        t.status = "waiting"
        blocked_after = self.get_blocked_set()
        unblocked = sorted(blocked_before - blocked_after)

        if unblocked:
            return (
                f"Задача {name} снова ожидает; разблокированы: {', '.join(unblocked)}"
            )
        return f"Задача {name} снова ожидает"

    def cmd_status(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда status требует 1 аргумент"
        name = args[0]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        eff = self.get_effective_status(name)
        return f"{name}: {eff}"

    def cmd_ready(self, args: list[str]) -> str:
        if args:
            return "ОШИБКА: команда ready не принимает аргументов"
        ready = self.compute_ready()
        if not ready:
            return "Готовы к выполнению: нет"
        return f"Готовы к выполнению: {', '.join(ready)}"

    def cmd_order(self, args: list[str]) -> str:
        if args:
            return "ОШИБКА: команда order не принимает аргументов"
        res = self.compute_order_and_stages()
        if res is None:
            cycle = self.find_any_cycle()
            chain = " → ".join(cycle) if cycle else ""
            return f"ОШИБКА: циклическая зависимость: {chain}"
        order, _ = res
        if not order:
            return "Порядок: нет задач"
        return f"Порядок: {', '.join(order)}"

    def cmd_stages(self, args: list[str]) -> str:
        if args:
            return "ОШИБКА: команда stages не принимает аргументов"
        res = self.compute_order_and_stages()
        if res is None:
            cycle = self.find_any_cycle()
            chain = " → ".join(cycle) if cycle else ""
            return f"ОШИБКА: циклическая зависимость: {chain}"
        _, stages = res
        if not stages:
            return "нет задач"
        return "\n".join(
            f"Этап {idx}: [{', '.join(st)}]" for idx, st in enumerate(stages, start=1)
        )

    def cmd_plan(self, args: list[str]) -> str:
        if args:
            return "ОШИБКА: команда plan не принимает аргументов"
        _, out = self.format_plan()
        return out

    def cmd_deadline(self, args: list[str]) -> str:
        if len(args) != 2:
            return "ОШИБКА: команда deadline требует 2 аргумента: ИМЯ ГГГГ-ММ-ДД"
        name, date_str = args[0], args[1]
        if name not in self.tasks:
            return f"ОШИБКА: задача {name} не найдена"
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            return f"ОШИБКА: неверный формат даты {date_str}"
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return f"ОШИБКА: несуществующая дата {date_str}"

        self.tasks[name].deadline = date_str
        return f"Задача {name}: дедлайн {date_str}"

    def cmd_overdue(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда overdue требует 1 аргумент: ГГГГ-ММ-ДД"
        date_str = args[0]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
            return f"ОШИБКА: неверный формат даты {date_str}"
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return f"ОШИБКА: несуществующая дата {date_str}"

        overdue = sorted(
            name
            for name, t in self.tasks.items()
            if t.status != "done" and t.deadline is not None and t.deadline < date_str
        )
        if not overdue:
            return "Просрочены: нет"
        return f"Просрочены: {', '.join(overdue)}"

    def cmd_save(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда save требует 1 аргумент: ФАЙЛ"
        filepath = args[0]
        data = {
            "tasks": [
                {
                    "name": t.name,
                    "title": t.title,
                    "deps": sorted(t.deps),
                    "status": t.status,
                    "deadline": t.deadline,
                }
                for t in self.tasks.values()
            ]
        }
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            return f"ОШИБКА: не удалось сохранить в файл {filepath}: {e}"
        return f"Сохранено в {filepath}"

    def cmd_load(self, args: list[str]) -> str:
        if len(args) != 1:
            return "ОШИБКА: команда load требует 1 аргумент: ФАЙЛ"
        filepath = args[0]
        if not os.path.isfile(filepath):
            return f"ОШИБКА: файл {filepath} не найден"
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
                return f"ОШИБКА: некорректный формат файла {filepath}"

            temp_sched = Scheduler()
            raw_deps_map: dict[str, list[str]] = {}

            for item in data["tasks"]:
                if not isinstance(item, dict):
                    return f"ОШИБКА: некорректная запись задачи в {filepath}"
                name = item.get("name")
                title = item.get("title", "")
                status = item.get("status", "waiting")
                deadline = item.get("deadline")
                deps = item.get("deps", [])

                if not isinstance(name, str) or not name or " " in name or "," in name:
                    return f"ОШИБКА: некорректное имя задачи в {filepath}"
                if name in temp_sched.tasks:
                    return f"ОШИБКА: дублирование задачи {name} в {filepath}"
                if not isinstance(title, str):
                    return f"ОШИБКА: некорректное название задачи {name}"
                if status not in ("waiting", "done", "failed"):
                    return f"ОШИБКА: некорректный статус задачи {name}"
                if deadline is not None:
                    if not isinstance(deadline, str) or not re.match(
                        r"^\d{4}-\d{2}-\d{2}$", deadline
                    ):
                        return f"ОШИБКА: некорректный дедлайн задачи {name}"
                    datetime.strptime(deadline, "%Y-%m-%d")
                if not isinstance(deps, list) or any(
                    not isinstance(d, str) for d in deps
                ):
                    return f"ОШИБКА: некорректные зависимости задачи {name}"

                t = Task(name, title)
                t.status = status
                t.deadline = deadline
                temp_sched.tasks[name] = t
                raw_deps_map[name] = deps

            for name, t in temp_sched.tasks.items():
                for d in raw_deps_map[name]:
                    if d not in temp_sched.tasks:
                        return f"ОШИБКА: неизвестная зависимость {d} у задачи {name}"
                    if d not in t.deps:
                        t.deps.add(d)
                        temp_sched.tasks[d].rdeps.add(name)

            if temp_sched.find_any_cycle() is not None:
                return f"ОШИБКА: в файле {filepath} обнаружена циклическая зависимость"

        except (OSError, json.JSONDecodeError, ValueError) as e:
            return f"ОШИБКА: не удалось загрузить файл {filepath}: {e}"

        self.tasks = temp_sched.tasks
        return f"Загружено задач: {len(self.tasks)}"

    def execute_command(self, line: str) -> str:
        parts = line.strip().split()
        if not parts:
            return ""
        cmd = parts[0]
        args = parts[1:]

        handlers = {
            "add": self.cmd_add,
            "dep": self.cmd_dep,
            "undep": self.cmd_undep,
            "remove": self.cmd_remove,
            "done": self.cmd_done,
            "fail": self.cmd_fail,
            "reset": self.cmd_reset,
            "status": self.cmd_status,
            "ready": self.cmd_ready,
            "order": self.cmd_order,
            "stages": self.cmd_stages,
            "plan": self.cmd_plan,
            "deadline": self.cmd_deadline,
            "overdue": self.cmd_overdue,
            "save": self.cmd_save,
            "load": self.cmd_load,
        }
        handler = handlers.get(cmd)
        if handler is None:
            return f"ОШИБКА: неизвестная команда '{cmd}'"
        return handler(args)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    sched = Scheduler()

    if len(sys.argv) == 1:
        for line in sys.stdin:
            if line.strip():
                print(sched.execute_command(line))
    elif len(sys.argv) == 2:
        err = sched.load_tasks_file(sys.argv[1])
        if err is not None:
            print(err, file=sys.stderr)
            sys.exit(1)
        ok, out = sched.format_plan()
        print(out)
        sys.exit(0 if ok else 1)
    else:
        print("Ошибка: неверное число аргументов", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

    

    


    
