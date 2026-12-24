"""Анализатор дневника событий.

Запуск: python eventlog.py ФАЙЛ [--bucket МИН] [--gap МИН]
Файл читается потоком, события в памяти не накапливаются.
"""
import os
import re
import sys
from datetime import date

SECONDS_IN_DAY = 86400
MAX_SECONDS = date.max.toordinal() * SECONDS_IN_DAY + SECONDS_IN_DAY - 1
DEFAULT_BUCKET = 60
DEFAULT_GAP = 30
MIN_SERIES = 3
BROKEN_EXAMPLES = 10

LINE_RE = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[ T]([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:(Z)|([+-])([0-9]{2}):?([0-9]{2}))?"
    r"\s*([|;\t])\s*([A-Za-z][A-Za-z0-9_]*)\s*(?:\11\s*(.*))?$"
)
CODE_RE = re.compile(r"""(?:^|[\s,;|])code\s*=\s*(?:"([^"]*)"|([^,]*))""")
UINT_RE = re.compile(r"^[0-9]+$")


class UsageError(ValueError):
    """Неверные аргументы командной строки (код 2)."""


class FileProblem(ValueError):
    """Файл не удалось прочитать (код 1)."""


def parse_line(line):
    """Строка журнала -> (секунды, тип, код ошибки или None) или None, если строка битая."""
    match = LINE_RE.match(line)
    if match is None:
        return None
    year, month, day, hour, minute, second = (int(match.group(i)) for i in range(1, 7))
    if hour > 23 or minute > 59 or second > 59:
        return None
    try:
        ordinal = date(year, month, day).toordinal()
    except ValueError:
        return None
    moment = ordinal * SECONDS_IN_DAY + hour * 3600 + minute * 60 + second
    if match.group(8) is not None:
        offset_hours, offset_minutes = int(match.group(9)), int(match.group(10))
        if offset_hours > 14 or offset_minutes > 59:
            return None
        offset = (offset_hours * 60 + offset_minutes) * 60
        moment += -offset if match.group(8) == "+" else offset
    if not SECONDS_IN_DAY <= moment <= MAX_SECONDS:
        return None
    code = None
    description = match.group(13)
    if description:
        found = CODE_RE.search(description)
        if found is not None:
            code = (found.group(1) if found.group(1) is not None else found.group(2)).strip()
    return moment, match.group(12).upper(), code


class Analyzer:
    """Накапливает статистику по событиям, не храня сами события."""

    def __init__(self, bucket, gap):
        self.bucket_seconds = bucket * 60
        self.gap_seconds = gap * 60
        self.total_lines = 0
        self.parsed = 0
        self.broken = 0
        self.examples = []
        self.types = {}            # тип -> число событий (порядок первого появления сохраняется)
        self.buckets = {}          # номер интервала -> число событий
        self.first = None
        self.last = None           # максимум времени
        self.out_of_order = 0
        self.gaps = []             # (начало, конец, минуты)
        self.series = []           # (первая, последняя, число, коды)
        self.run = None            # текущая серия ERROR: [первая, последняя, число, коды]

    def add_broken(self, number, text):
        self.broken += 1
        if len(self.examples) < BROKEN_EXAMPLES:
            self.examples.append((number, text))

    def close_run(self):
        run = self.run
        if run is not None and run[2] >= MIN_SERIES:
            self.series.append((run[0], run[1], run[2], sorted(run[3])))
        self.run = None

    def add_event(self, moment, kind, code):
        self.parsed += 1
        self.types[kind] = self.types.get(kind, 0) + 1
        index = moment // self.bucket_seconds
        self.buckets[index] = self.buckets.get(index, 0) + 1
        if self.first is None or moment < self.first:
            self.first = moment
        if self.last is None:
            self.last = moment
        elif moment < self.last:
            self.out_of_order += 1
        else:
            if moment - self.last > self.gap_seconds:
                self.gaps.append((self.last, moment, (moment - self.last) // 60))
            self.last = moment
        if kind == "ERROR":
            if self.run is None:
                self.run = [moment, moment, 0, set()]
            self.run[1] = moment
            self.run[2] += 1
            if code is not None:
                self.run[3].add(code)
        else:
            self.close_run()

    def feed(self, number, raw):
        text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        line = text.strip()
        if not line:
            return
        self.total_lines += 1
        parsed = parse_line(line)
        if parsed is None:
            self.add_broken(number, text)
        else:
            self.add_event(*parsed)


def analyze(path, bucket, gap):
    analyzer = Analyzer(bucket, gap)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as source:
            for number, raw in enumerate(source, 1):
                if number == 1 and raw.startswith(b"\xef\xbb\xbf"):
                    raw = raw[3:]
                analyzer.feed(number, raw)
    except OSError:
        raise FileProblem(f"не удалось открыть файл {path}") from None
    analyzer.close_run()
    return analyzer, size


def spaced(number):
    return f"{number:,}".replace(",", " ")


def file_size(size):
    if size < 1024:
        return f"{size} Б"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} КБ"
    return f"{size / 1024 / 1024:.1f} МБ"


def plural(number, forms):
    """forms = (1 событие, 2 события, 5 событий)."""
    if number % 10 == 1 and number % 100 != 11:
        word = forms[0]
    elif 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        word = forms[1]
    else:
        word = forms[2]
    return f"{spaced(number)} {word}"


EVENTS = ("событие", "события", "событий")
ERRORS = ("ошибка", "ошибки", "ошибок")


class Clock:
    """Форматирование времени: с датой, если события приходятся на разные даты."""

    def __init__(self, first, last):
        self.with_date = first is not None and first // SECONDS_IN_DAY != last // SECONDS_IN_DAY

    def full(self, moment):
        day, rest = divmod(moment, SECONDS_IN_DAY)
        text = f"{rest // 3600:02d}:{rest % 3600 // 60:02d}:{rest % 60:02d}"
        return f"{date.fromordinal(day).isoformat()} {text}" if self.with_date else text

    def interval(self, start, end):
        day, rest = divmod(start, SECONDS_IN_DAY)
        head = f"{rest // 3600:02d}:{rest % 3600 // 60:02d}"
        if self.with_date:
            head = f"{date.fromordinal(day).isoformat()} {head}"
        rest = end % SECONDS_IN_DAY
        return f"{head}–{rest // 3600:02d}:{rest % 3600 // 60:02d}"


def peak_lines(analyzer, bucket):
    if not analyzer.buckets:
        return ["  нет данных"]
    clock = Clock(analyzer.first, analyzer.last)
    counts = analyzer.buckets
    low, high = min(counts), max(counts)
    best = max(counts.values())
    top = min(index for index, count in counts.items() if count == best)
    total = high - low + 1
    if len(counts) < total:   # есть пустые интервалы: самый ранний из них
        quiet, quiet_count, expected = None, 0, low
        for index in sorted(counts):
            if index != expected:
                quiet = expected
                break
            expected = index + 1
    else:
        quiet_count = min(counts.values())
        quiet = min(index for index, count in counts.items() if count == quiet_count)
    size = analyzer.bucket_seconds

    def label(index, count):
        return f"{clock.interval(index * size, index * size + size)} ({plural(count, EVENTS)})"

    return [f"  Максимальная нагрузка: {label(top, best)}",
            f"  Минимальная нагрузка: {label(quiet, quiet_count)}",
            f"  Среднее за {bucket} мин: {analyzer.parsed / total:.1f}"]


def build_report(path, analyzer, size, bucket, gap):
    name = os.path.basename(path.replace("\\", "/"))
    lines = [f"Отчёт по файлу {name}:", f"  Размер файла: {file_size(size)}",
             f"  Всего строк: {spaced(analyzer.total_lines)}", f"  Успешно разобрано: {spaced(analyzer.parsed)}"]
    if analyzer.broken:
        lines.append(f"  Битых строк: {spaced(analyzer.broken)} (пропущены)")
    else:
        lines.append("  Битых строк: 0")
    if analyzer.out_of_order:
        lines.append(f"  Записано не по порядку времени: {spaced(analyzer.out_of_order)}")
    lines.append("")
    if analyzer.examples:
        lines.append("Примеры битых строк:")
        lines.extend(f"  строка {number}: {text}" for number, text in analyzer.examples)
        lines.append("")
    lines.append("Статистика по типам событий:")
    if analyzer.types:
        width = max(len(kind) for kind in analyzer.types) + 2
        counts = [spaced(count) for count in analyzer.types.values()]
        count_width = max(len(text) for text in counts)
        for (kind, count), text in zip(analyzer.types.items(), counts):
            lines.append(f"  {kind.ljust(width)}: {text.rjust(count_width)} ({count / analyzer.parsed * 100:.1f}%)")
    else:
        lines.append("  нет событий")
    clock = Clock(analyzer.first, analyzer.last)
    lines += ["", "Пики активности:"] + peak_lines(analyzer, bucket)
    lines += ["", f"Подозрительные промежутки (более {gap} мин без событий):"]
    if analyzer.gaps:
        lines.extend(f"  {clock.full(start)} – {clock.full(end)} ({spaced(minutes)} мин)" for start, end, minutes in analyzer.gaps)
    else:
        lines.append("  не обнаружено")
    lines += ["", "Серии ошибок:"]
    if analyzer.series:
        for first, last, number, codes in analyzer.series:
            tail = f" (code={', '.join(codes)})" if codes else ""
            lines.append(f"  {clock.full(first)}–{clock.full(last)}: {plural(number, ERRORS)} подряд{tail} - ВОЗМОЖНЫЙ СБОЙ")
    else:
        lines.append("  не обнаружено")
    return "\n".join(lines)


def parse_args(argv):
    """Возвращает (файл, bucket, gap) или бросает UsageError."""
    path = None
    values = {}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--bucket", "--gap"):
            if i + 1 >= len(argv):
                raise UsageError(f"после {arg} нужно указать число минут")
            if arg in values:
                raise UsageError(f"{arg} указан дважды")
            if UINT_RE.match(argv[i + 1]) is None:
                raise UsageError(f"{arg}: нужно целое число минут не меньше 0, получено '{argv[i + 1]}'")
            values[arg] = int(argv[i + 1])
            i += 2
        elif arg.startswith("--"):
            raise UsageError(f"неизвестный параметр {arg}")
        elif path is not None:
            raise UsageError("нужно указать ровно один файл")
        else:
            path = arg
            i += 1
    if path is None:
        raise UsageError("не указан файл. Запуск: python eventlog.py ФАЙЛ [--bucket МИН] [--gap МИН]")
    bucket = values.get("--bucket", DEFAULT_BUCKET)
    if bucket < 1:
        raise UsageError("--bucket: нужно целое число минут больше 0")
    if 1440 % bucket != 0:
        raise UsageError(f"--bucket: сутки (1440 мин) должны делиться на {bucket} без остатка")
    return path, bucket, values.get("--gap", DEFAULT_GAP)


def main(argv):
    try:
        path, bucket, gap = parse_args(argv)
    except UsageError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2
    try:
        analyzer, size = analyze(path, bucket, gap)
    except FileProblem as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(build_report(path, analyzer, size, bucket, gap) + "\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
