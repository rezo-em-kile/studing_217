import heapq
import re
import sys
from dataclasses import dataclass
from typing import Iterable, TextIO

RECORD_PATTERN = re.compile(
    r"^\s*(?P<title>[^:]+?)\s*:\s*прибытие\s+(?P<arr>\S+)\s*,\s*отправление\s+(?P<dep>\S+)\s*$",
    re.IGNORECASE,
)
CLOCK_PATTERN = re.compile(r"^(?P<hh>\d{1,2}):(?P<mm>\d{2})$")
MAX_STAY_MINUTES = 120


class ScheduleValidationError(Exception):
    def __init__(self, reason: str, exit_code: int = 1) -> None:
        super().__init__(reason)
        self.reason = reason
        self.exit_code = exit_code


@dataclass(slots=True)
class TrainRecord:
    index: int
    title: str
    arr_min: int
    dep_min: int
    arr_label: str
    dep_label: str


def _parse_clock(raw_token: str, allow_24: bool) -> tuple[int, str]:
    match = CLOCK_PATTERN.match(raw_token)
    if not match:
        raise ValueError(f"некорректный формат времени '{raw_token}'")
    hours = int(match.group("hh"))
    minutes = int(match.group("mm"))
    if minutes > 59:
        raise ValueError(f"недопустимое значение минут в '{raw_token}'")
    if hours == 24 and minutes == 0 and allow_24:
        return 24 * 60, "24:00"
    if hours > 23:
        raise ValueError(f"недопустимое значение часов в '{raw_token}'")
    return hours * 60 + minutes, f"{hours:02d}:{minutes:02d}"


def parse_schedule_lines(lines: Iterable[str]) -> list[TrainRecord]:
    records: list[TrainRecord] = []
    known_titles: set[str] = set()

    for line_num, raw_line in enumerate(lines, start=1):
        if line_num == 1 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]

        cleaned = raw_line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue

        line_match = RECORD_PATTERN.match(raw_line)
        if not line_match:
            raise ScheduleValidationError(f"строка {line_num}: неверный синтаксис записи")

        title = line_match.group("title").strip()
        if not title:
            raise ScheduleValidationError(f"строка {line_num}: пустое название поезда")
        if title in known_titles:
            raise ScheduleValidationError(f"строка {line_num}: дублирующийся поезд '{title}'")

        raw_arr = line_match.group("arr")
        raw_dep = line_match.group("dep")

        try:
            arr_min, arr_label = _parse_clock(raw_arr, allow_24=False)
        except ValueError as err:
            raise ScheduleValidationError(f"строка {line_num} ({title}): {err}") from err

        try:
            dep_min, dep_label = _parse_clock(raw_dep, allow_24=True)
        except ValueError as err:
            raise ScheduleValidationError(f"строка {line_num} ({title}): {err}") from err

        duration = dep_min - arr_min if dep_min >= arr_min else (24 * 60 - arr_min) + dep_min
        if duration <= 0 or duration > MAX_STAY_MINUTES:
            raise ScheduleValidationError(
                f"строка {line_num}: поезд '{title}' имеет недопустимую длительность стоянки"
            )

        known_titles.add(title)
        records.append(
            TrainRecord(
                index=len(records),
                title=title,
                arr_min=arr_min,
                dep_min=arr_min + duration,
                arr_label=arr_label,
                dep_label=dep_label,
            )
        )

    return records


class StationDispatcher:
    def __init__(self, trains: list[TrainRecord]) -> None:
        self._ordered_trains = sorted(trains, key=lambda item: (item.arr_min, item.index))

    def allocate(self) -> list[list[TrainRecord]]:
        if not self._ordered_trains:
            return []

        busy_platforms: list[tuple[int, int]] = []  # (время_освобождения, номер_платформы)
        free_platform_ids: list[int] = []
        platform_logs: list[list[TrainRecord]] = []

        for train in self._ordered_trains:
            while busy_platforms and busy_platforms[0][0] <= train.arr_min:
                _, released_id = heapq.heappop(busy_platforms)
                heapq.heappush(free_platform_ids, released_id)

            if free_platform_ids:
                assigned_id = heapq.heappop(free_platform_ids)
            else:
                assigned_id = len(platform_logs)
                platform_logs.append([])

            platform_logs[assigned_id].append(train)
            heapq.heappush(busy_platforms, (train.dep_min, assigned_id))

        return platform_logs


def render_schedule_report(platform_logs: list[list[TrainRecord]]) -> str:
    if not platform_logs:
        return "Минимальное количество платформ: 0"

    output_lines = [
        f"Минимальное количество платформ: {len(platform_logs)}",
        "",
        "Распределение по платформам:",
    ]
    for idx, assigned_trains in enumerate(platform_logs, start=1):
        formatted_entries = ", ".join(
            f"{t.title} ({t.arr_label}\u2013{t.dep_label})" for t in assigned_trains
        )
        output_lines.append(f"  Платформа {idx}: {formatted_entries}")

    return "\n".join(output_lines)


def _read_source(args: list[str]) -> list[str]:
    if len(args) > 1:
        raise ScheduleValidationError("ожидался не более одного аргумента с путём к файлу", exit_code=2)
    if len(args) == 1:
        file_path = args[0]
        try:
            with open(file_path, "r", encoding="utf-8") as handle:
                return handle.readlines()
        except OSError as err:
            raise ScheduleValidationError(f"не удалось открыть файл '{file_path}': {err}", exit_code=1) from err

    stdin_stream: TextIO = sys.stdin
    return stdin_stream.readlines()


def main(argv: list[str] | None = None) -> int:
    cli_args = sys.argv[1:] if argv is None else argv
    try:
        raw_lines = _read_source(cli_args)
        trains = parse_schedule_lines(raw_lines)
        dispatcher = StationDispatcher(trains)
        logs = dispatcher.allocate()
        print(render_schedule_report(logs))
        return 0
    except ScheduleValidationError as err:
        print(f"Ошибка: {err.reason}", file=sys.stderr)
        return err.exit_code


if __name__ == "__main__":
    sys.exit(main())