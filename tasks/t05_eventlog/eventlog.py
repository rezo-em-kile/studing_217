"""Анализатор дневника событий: python eventlog.py ФАЙЛ [--bucket МИН] [--gap МИН]"""
import os
import re
import sys
from datetime import datetime, timedelta

LINE = re.compile(
    r"[ \t]*(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:?\d{2})?"
    r"[ \t]*([|;\t])[ \t]*([A-Za-z][A-Za-z0-9_]*)[ \t]*(?:\8[ \t]*(.*?))?[ \t]*",
    re.ASCII | re.S)
FIELD = re.compile(r'[ \t]*([^\s=,]+)[ \t]*=[ \t]*("[^"]*"|[^,]*)')
INT = re.compile(r"[0-9]+", re.ASCII)


class UsageError(Exception):
    pass


def parse_args(argv):
    path, bucket, gap = None, 60, 30
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--bucket", "--gap") or arg.startswith(("--bucket=", "--gap=")):
            if "=" in arg:
                name, value = arg.split("=", 1)
            else:
                name = arg
                i += 1
                if i >= len(argv):
                    raise UsageError(f"у параметра {name} нет значения")
                value = argv[i]
            if not INT.fullmatch(value):
                raise UsageError(f"значение {name} должно быть целым неотрицательным числом, получено {value!r}")
            number = int(value)
            if name == "--bucket":
                if number <= 0 or 1440 % number:
                    raise UsageError("--bucket должен быть положительным и делить сутки (1440 мин) без остатка")
                bucket = number
            else:
                gap = number
        elif arg.startswith("-") and len(arg) > 1:
            raise UsageError(f"неизвестный параметр {arg}")
        else:
            if path is not None:
                raise UsageError("нужно указать ровно один файл")
            path = arg
        i += 1
    if path is None:
        raise UsageError("не указан файл. Запуск: python eventlog.py ФАЙЛ [--bucket МИН] [--gap МИН]")
    return path, bucket, gap


def parse_line(text):
    m = LINE.fullmatch(text)
    if not m:
        return None
    year, month, day, hour, minute, second = (int(m.group(k)) for k in range(1, 7))
    try:
        moment = datetime(year, month, day, hour, minute, second)
        tz = m.group(7)
        if tz and tz != "Z":
            digits = tz[1:].replace(":", "")
            hours, minutes = int(digits[:2]), int(digits[2:])
            if hours > 14 or minutes > 59:
                return None
            offset = timedelta(hours=hours, minutes=minutes)
            moment = moment - offset if tz[0] == "+" else moment + offset
    except (ValueError, OverflowError):
        return None
    return moment, m.group(9).upper(), m.group(10) or ""


def find_codes(description):
    codes = []
    pos, size = 0, len(description)
    while pos < size:
        m = FIELD.match(description, pos)
        if m:
            if m.group(1) == "code":
                value = m.group(2).strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1].strip()
                if value:
                    codes.append(value)
            pos = m.end()
        comma = description.find(",", pos)
        pos = comma + 1 if comma >= 0 else size
    return codes


def num(n):
    return f"{n:,}".replace(",", " ")


def plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def events_word(n):
    return f"{num(n)} {plural(n, 'событие', 'события', 'событий')}"


def size_text(size):
    if size < 1024:
        return f"{size} Б"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} КБ"
    return f"{size / 1024 / 1024:.1f} МБ"


def analyze(path, bucket, gap):
    total = broken = out_of_order = parsed = 0
    examples = []
    types = {}
    buckets = {}
    first = last = prev_max = None
    gaps = []
    series = []
    run_count, run_first, run_last, run_codes = 0, None, None, set()
    limit = timedelta(minutes=gap)

    def close_run():
        if run_count >= 3:
            series.append((run_first, run_last, run_count, sorted(run_codes)))

    with open(path, encoding="utf-8-sig", errors="replace", newline=None) as file:
        for number, raw in enumerate(file, 1):
            text = raw.rstrip("\r\n")
            if not text.strip():
                continue
            total += 1
            event = parse_line(text)
            if event is None:
                broken += 1
                if len(examples) < 10:
                    examples.append((number, text))
                continue
            moment, kind, description = event
            parsed += 1
            types[kind] = types.get(kind, 0) + 1
            index = (moment.toordinal() * 1440 + moment.hour * 60 + moment.minute) // bucket
            buckets[index] = buckets.get(index, 0) + 1
            if first is None or moment < first:
                first = moment
            if last is None or moment > last:
                last = moment
            if prev_max is not None:
                if moment < prev_max:
                    out_of_order += 1
                elif moment - prev_max > limit:
                    gaps.append((prev_max, moment, int((moment - prev_max).total_seconds() // 60)))
            if prev_max is None or moment > prev_max:
                prev_max = moment
            if kind == "ERROR":
                if run_count == 0:
                    run_first, run_codes = moment, set()
                run_count += 1
                run_last = moment
                run_codes.update(find_codes(description))
            else:
                close_run()
                run_count = 0
    close_run()
    return dict(total=total, broken=broken, examples=examples, parsed=parsed, types=types, buckets=buckets,
                first=first, last=last, out_of_order=out_of_order, gaps=gaps, series=series)


def build_report(path, bucket, gap, d):
    multi = d["first"] is not None and d["first"].date() != d["last"].date()

    def stamp(moment):
        return moment.isoformat(sep=" ") if multi else moment.time().isoformat()

    def interval(index):
        days, rest = divmod(index * bucket, 1440)
        start = datetime.fromordinal(days) + timedelta(minutes=rest)
        end = start + timedelta(minutes=bucket)
        return f"{start.isoformat(sep=' ', timespec='minutes') if multi else start.strftime('%H:%M')}–{end:%H:%M}"

    name = re.split(r"[\\/]", path)[-1]
    out = [f"Отчёт по файлу {name}:",
           f"  Размер файла: {size_text(os.path.getsize(path))}",
           f"  Всего строк: {num(d['total'])}",
           f"  Успешно разобрано: {num(d['parsed'])}"]
    out.append(f"  Битых строк: {num(d['broken'])} (пропущены)" if d["broken"] else "  Битых строк: 0")
    if d["out_of_order"]:
        out.append(f"  Записано не по порядку времени: {num(d['out_of_order'])}")
    if d["broken"]:
        out += ["", "Примеры битых строк:"]
        out += [f"  строка {n}: {t}" for n, t in d["examples"]]

    out += ["", "Статистика по типам событий:"]
    types = d["types"]
    if not types:
        out.append("  нет событий")
    else:
        width = max(map(len, types)) + 2
        cw = max(len(num(c)) for c in types.values())
        for kind, count in types.items():
            out.append(f"  {kind.ljust(width)}: {num(count).rjust(cw)} ({count / d['parsed'] * 100:.1f}%)")

    out += ["", "Пики активности:"]
    buckets = d["buckets"]
    if not buckets:
        out.append("  нет данных")
    else:
        lo, hi = min(buckets), max(buckets)
        best = max(buckets.values())
        peak = min(i for i, c in buckets.items() if c == best)
        if hi - lo + 1 > len(buckets):
            quiet, low = lo, 0
            while quiet in buckets:
                quiet += 1
        else:
            low = min(buckets.values())
            quiet = min(i for i, c in buckets.items() if c == low)
        out.append(f"  Максимальная нагрузка: {interval(peak)} ({events_word(best)})")
        out.append(f"  Минимальная нагрузка: {interval(quiet)} ({events_word(low)})")
        out.append(f"  Среднее за {bucket} мин: {d['parsed'] / (hi - lo + 1):.1f}")

    out += ["", f"Подозрительные промежутки (более {gap} мин без событий):"]
    out += [f"  {stamp(a)} – {stamp(b)} ({minutes} мин)" for a, b, minutes in d["gaps"]] or ["  не обнаружено"]

    out += ["", "Серии ошибок:"]
    for a, b, count, codes in d["series"]:
        extra = f" (code={', '.join(codes)})" if codes else ""
        out.append(f"  {stamp(a)}–{stamp(b)}: {num(count)} {plural(count, 'ошибка', 'ошибки', 'ошибок')} "
                   f"подряд{extra} - ВОЗМОЖНЫЙ СБОЙ")
    if not d["series"]:
        out.append("  не обнаружено")
    return out


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        path, bucket, gap = parse_args(argv)
    except UsageError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2
    if not os.path.isfile(path):
        print(f"Ошибка: файл не найден: {path}", file=sys.stderr)
        return 1
    try:
        data = analyze(path, bucket, gap)
    except OSError as error:
        print(f"Ошибка: не удалось прочитать файл {path}: {error.strerror or error}", file=sys.stderr)
        return 1
    print("\n".join(build_report(path, bucket, gap, data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))