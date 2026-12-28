import heapq
import re
import sys

MAX_DURATION_MIN = 120

RECORD_RE = re.compile(
    r"^(?P<title>.*?)\s*:\s*прибытие\s+(?P<t_in>\S+)\s*,\s*отправление\s+(?P<t_out>\S+)\s*$",
    re.IGNORECASE,
)
CLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})$")

def report_error(details: str, exit_code: int = 1) -> None:
    print(f"Ошибка: {details}", file=sys.stderr)
    sys.exit(exit_code)

def validate_clock(raw_str: str, row_idx: int, kind: str, is_departure: bool) -> tuple[int, int]:
    match = CLOCK_RE.match(raw_str)
    if not match:
        report_error(f"строка {row_idx}: некорректное время {kind} «{raw_str}», нужен формат ЧЧ:ММ")

    hh = int(match.group(1))
    mm = int(match.group(2))

    if mm > 59:
        report_error(f"строка {row_idx}: некорректное время {kind} «{raw_str}», минут должно быть от 00 до 59")

    if is_departure and hh == 24 and mm == 0:
        return hh, mm

    if hh > 23:
        report_error(f"строка {row_idx}: некорректное время {kind} «{raw_str}», часов должно быть от 0 до 23")

    return hh, mm

def load_schedule_source() -> str:
    if len(sys.argv) > 2:
        report_error("слишком много аргументов, укажите один файл или передайте расписание через stdin", exit_code=2)

    if len(sys.argv) == 2:
        path = sys.argv[1]
        try:
            with open(path, "rb") as src:
                payload = src.read()
        except OSError as err:
            report_error(f"не удалось открыть файл «{path}»: {err.strerror or err}")
    else:
        payload = sys.stdin.buffer.read()

    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        report_error("файл должен быть в кодировке UTF-8")

def parse_schedule_lines(text: str) -> list[tuple[int, int, str, str, str]]:
    records = []
    used_titles = set()

    for row_idx, line in enumerate(text.splitlines(), start=1):
        clean_line = line.strip()
        if not clean_line or clean_line.startswith("#"):
            continue

        matched = RECORD_RE.match(clean_line)
        if not matched:
            report_error(
                f"строка {row_idx}: не удалось разобрать «{clean_line}», "
                f"ожидается «Название: прибытие ЧЧ:ММ, отправление ЧЧ:ММ»"
            )

        title = matched.group("title").strip()
        if not title:
            report_error(f"строка {row_idx}: пустое название поезда")

        if title in used_titles:
            report_error(f"строка {row_idx}: поезд «{title}» уже встречался в расписании")
        used_titles.add(title)

        in_hh, in_mm = validate_clock(matched.group("t_in"), row_idx, "прибытия", is_departure=False)
        out_hh, out_mm = validate_clock(matched.group("t_out"), row_idx, "отправления", is_departure=True)

        in_mins = in_hh * 60 + in_mm
        out_mins = out_hh * 60 + out_mm

        if out_mins == in_mins:
            report_error(f"строка {row_idx}: поезд «{title}» прибывает и отправляется в одно время")

        if out_mins < in_mins:
            out_mins += 1440

        if out_mins - in_mins > MAX_DURATION_MIN:
            report_error(f"строка {row_idx}: поезд «{title}» стоит на платформе дольше 2 часов")

        records.append((in_mins, out_mins, title, f"{in_hh:02d}:{in_mm:02d}", f"{out_hh:02d}:{out_mm:02d}"))

    return records

def assign_platforms(records: list[tuple[int, int, str, str, str]]) -> list[list[str]]:
    if not records:
        return []

    ordered = sorted(records, key=lambda rec: rec[0])
    active_heap: list[tuple[int, int]] = []
    available_heap: list[int] = []
    allocation: list[list[str]] = []

    for in_mins, out_mins, title, in_str, out_str in ordered:
        while active_heap and active_heap[0][0] <= in_mins:
            _, freed_num = heapq.heappop(active_heap)
            heapq.heappush(available_heap, freed_num)

        if available_heap:
            target = heapq.heappop(available_heap)
        else:
            target = len(allocation)
            allocation.append([])

        allocation[target].append(f"{title} ({in_str}\u2013{out_str})")
        heapq.heappush(active_heap, (out_mins, target))

    return allocation

def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    raw_text = load_schedule_source()
    train_records = parse_schedule_lines(raw_text)
    platform_lists = assign_platforms(train_records)

    print(f"Минимальное количество платформ: {len(platform_lists)}")
    if platform_lists:
        print()
        print("Распределение по платформам:")
        for number, items in enumerate(platform_lists, start=1):
            print(f"  Платформа {number}: {', '.join(items)}")

if __name__ == "__main__":
    main()
