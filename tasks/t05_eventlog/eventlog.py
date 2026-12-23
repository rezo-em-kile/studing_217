from datetime import datetime, timedelta, timezone
import os
import re
import sys

TIMESTAMP_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:\d{2}|[+-]\d{4})?$"
)
TYPE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
KV_RE = re.compile(r'([A-Za-z0-9_.-]+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^,\s]+))')
LINE_RE = re.compile(
    r"^[ \t]*"
    r"(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}|[+-]\d{4})?)"
    r"[ \t]*(?P<sep>[|;\t])[ \t]*"
    r"(?P<type>[A-Za-z][A-Za-z0-9_]*)"
    r"(?:[ \t]*(?P=sep)[ \t]*(?P<desc>.*))?[ \t]*$"
)


def fmt_int(n):
    return f"{n:,}".replace(",", " ")


def plural_ru(n, form1, form2, form5):
    rem100 = abs(n) % 100
    rem10 = abs(n) % 10
    if 11 <= rem100 <= 14:
        return form5
    if rem10 == 1:
        return form1
    if 2 <= rem10 <= 4:
        return form2
    return form5


def format_size(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    kb = num_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.1f} КБ"
    mb = kb / 1024.0
    return f"{mb:.1f} МБ"


def validate_input_file(file_path):
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"файл '{file_path}' не существует")
    if os.path.isdir(file_path):
        raise IsADirectoryError(f"указанный путь '{file_path}' является директорией")
    if not os.access(file_path, os.R_OK):
        raise PermissionError(f"нет прав на чтение файла '{file_path}'")


def parse_args(argv):
    file_path = None
    bucket = 60
    gap = 30
    seen = set()

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg.startswith("-"):
            if "=" in arg:
                flag, val_str = arg.split("=", 1)
                has_val = True
            else:
                flag = arg
                val_str = None
                has_val = False

            if flag in seen:
                raise ValueError(f"параметр {flag} указан дважды")
            seen.add(flag)

            if flag not in ("--bucket", "--gap"):
                raise ValueError(f"неизвестный параметр '{flag}'")

            if not has_val:
                if i + 1 >= len(argv):
                    raise ValueError(f"не указано значение для параметра {flag}")
                i += 1
                val_str = argv[i]

            if not val_str:
                raise ValueError(f"значение параметра {flag} не может быть пустым")

            if not (val_str.isascii() and val_str.isdigit()):
                raise ValueError(
                    f"параметр {flag} должен быть положительным целым числом"
                )
            val = int(val_str)

            if flag == "--bucket":
                if val <= 0 or 1440 % val != 0:
                    raise ValueError(
                        "параметр --bucket должен быть делителем 1440 (1, 15, 30, 60, ...)"
                    )
                bucket = val
            else:
                if val < 0:
                    raise ValueError("параметр --gap не может быть отрицательным")
                gap = val
        else:
            if file_path is not None:
                raise ValueError("указано слишком много входных файлов")
            file_path = arg
        i += 1

    if file_path is None:
        raise ValueError("не указан входной файл журнала")
    return file_path, bucket, gap


def parse_timestamp(ts_str):
    match = TIMESTAMP_RE.match(ts_str)
    if not match:
        return None
    year, month, day, hour, minute, second = (int(match.group(k)) for k in range(1, 7))
    tz_str = match.group(7)

    if tz_str is None or tz_str == "Z":
        tz = timezone.utc
    else:
        sign = 1 if tz_str[0] == "+" else -1
        rest = tz_str[1:].replace(":", "")
        tz_h = int(rest[:2])
        tz_m = int(rest[2:4])
        if tz_h > 14 or tz_m > 59:
            return None
        tz = timezone(timedelta(hours=sign * tz_h, minutes=sign * tz_m))

    try:
        dt = datetime(year, month, day, hour, minute, second, tzinfo=tz)
    except ValueError:
        return None
    return dt.astimezone(timezone.utc)


def extract_codes(desc):
    codes = []
    for m in KV_RE.finditer(desc):
        if m.group(1) == "code":
            val = m.group(2) if m.group(2) is not None else m.group(3)
            if val is not None:
                codes.append(val)
    return codes


def parse_log_line(raw_line):
    line = raw_line.rstrip("\r\n")
    m = LINE_RE.match(line)
    if not m:
        return None

    dt_utc = parse_timestamp(m.group("ts"))
    if dt_utc is None:
        return None

    ev_type = m.group("type")
    if not TYPE_RE.match(ev_type):
        return None

    desc = (m.group("desc") or "").strip(" \t")
    return dt_utc, ev_type.upper(), desc


def format_dt(dt, show_date):
    if show_date:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    return dt.strftime("%H:%M:%S")


def format_bucket(bucket_idx, bucket_min, show_date):
    total_start = bucket_idx * bucket_min
    total_end = total_start + bucket_min
    epoch_day = datetime(1970, 1, 1, tzinfo=timezone.utc)
    dt_start = epoch_day + timedelta(minutes=total_start)
    dt_end = epoch_day + timedelta(minutes=total_end)
    if show_date:
        return f"{dt_start.strftime('%Y-%m-%d %H:%M')}\u2013{dt_end.strftime('%H:%M')}"
    return f"{dt_start.strftime('%H:%M')}\u2013{dt_end.strftime('%H:%M')}"


def analyze_file(file_path, bucket_min, gap_min):
    validate_input_file(file_path)
    file_size = os.path.getsize(file_path)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

    total_non_empty = 0
    parsed_count = 0
    broken_count = 0
    broken_samples = []
    out_of_order = 0

    type_counts = {}
    bucket_counts = {}

    min_dt = None
    max_dt = None
    gaps = []

    err_streak_count = 0
    err_first_dt = None
    err_last_dt = None
    err_codes = set()
    streaks = []

    def flush_streak():
        nonlocal err_streak_count, err_first_dt, err_last_dt, err_codes
        if err_streak_count >= 3:
            streaks.append(
                (err_first_dt, err_last_dt, err_streak_count, sorted(err_codes))
            )
        err_streak_count = 0
        err_first_dt = None
        err_last_dt = None
        err_codes = set()

    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        for line_no, raw in enumerate(f, 1):
            if line_no == 1:
                raw = raw.lstrip("\ufeff")
            line_no_nl = raw.rstrip("\r\n")
            if not line_no_nl.strip():
                continue
            total_non_empty += 1

            parsed = parse_log_line(line_no_nl)
            if parsed is None:
                broken_count += 1
                if len(broken_samples) < 10:
                    broken_samples.append((line_no, line_no_nl))
                continue

            dt_utc, ev_type, desc = parsed
            parsed_count += 1
            type_counts[ev_type] = type_counts.get(ev_type, 0) + 1

            minutes_since_epoch = int((dt_utc - epoch).total_seconds() // 60)
            b_idx = minutes_since_epoch // bucket_min
            bucket_counts[b_idx] = bucket_counts.get(b_idx, 0) + 1

            if min_dt is None or dt_utc < min_dt:
                min_dt = dt_utc

            if max_dt is None:
                max_dt = dt_utc
            elif dt_utc < max_dt:
                out_of_order += 1
            else:
                diff_sec = (dt_utc - max_dt).total_seconds()
                if diff_sec > gap_min * 60:
                    gaps.append((max_dt, dt_utc, int(diff_sec // 60)))
                max_dt = dt_utc

            if ev_type == "ERROR":
                if err_streak_count == 0:
                    err_first_dt = dt_utc
                err_last_dt = dt_utc
                err_streak_count += 1
                err_codes.update(extract_codes(desc))
            else:
                flush_streak()

    flush_streak()

    return {
        "file_name": os.path.basename(file_path),
        "file_size": file_size,
        "total_non_empty": total_non_empty,
        "parsed_count": parsed_count,
        "broken_count": broken_count,
        "broken_samples": broken_samples,
        "out_of_order": out_of_order,
        "type_counts": type_counts,
        "bucket_counts": bucket_counts,
        "min_dt": min_dt,
        "max_dt": max_dt,
        "gaps": gaps,
        "streaks": streaks,
    }


def print_report(res, bucket_min, gap_min):
    print(f"Отчёт по файлу {res['file_name']}:")
    print(f"  Размер файла: {format_size(res['file_size'])}")
    print(f"  Всего строк: {fmt_int(res['total_non_empty'])}")
    print(f"  Успешно разобрано: {fmt_int(res['parsed_count'])}")
    if res["broken_count"] == 0:
        print("  Битых строк: 0")
    else:
        print(f"  Битых строк: {fmt_int(res['broken_count'])} (пропущены)")
    if res["out_of_order"] > 0:
        print(f"  Записано не по порядку времени: {fmt_int(res['out_of_order'])}")

    if res["broken_samples"]:
        print("\nПримеры битых строк:")
        for line_no, text in res["broken_samples"]:
            print(f"  строка {fmt_int(line_no)}: {text}")

    print("\nСтатистика по типам событий:")
    type_counts = res["type_counts"]
    if not type_counts:
        print("  нет событий")
    else:
        width = max(len(t) for t in type_counts) + 2
        num_w = max(len(fmt_int(c)) for c in type_counts.values())
        total = res["parsed_count"]
        for t, cnt in type_counts.items():
            pct = cnt / total * 100.0
            cnt_str = fmt_int(cnt).rjust(num_w)
            print(f"  {t.ljust(width)}: {cnt_str} ({pct:.1f}%)")

    show_date = (
        res["min_dt"] is not None
        and res["max_dt"] is not None
        and res["min_dt"].date() != res["max_dt"].date()
    )

    print("\nПики активности:")
    if res["parsed_count"] == 0:
        print("  нет данных")
    else:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        first_b = int((res["min_dt"] - epoch).total_seconds() // 60) // bucket_min
        last_b = int((res["max_dt"] - epoch).total_seconds() // 60) // bucket_min
        b_counts = res["bucket_counts"]

        max_b, max_val = None, -1
        min_b, min_val = None, None
        num_buckets = last_b - first_b + 1
        for b in range(first_b, last_b + 1):
            c = b_counts.get(b, 0)
            if c > max_val:
                max_val = c
                max_b = b
            if min_val is None or c < min_val:
                min_val = c
                min_b = b

        avg_val = res["parsed_count"] / num_buckets
        print(
            f"  Максимальная нагрузка: {format_bucket(max_b, bucket_min, show_date)} "
            f"({fmt_int(max_val)} {plural_ru(max_val, 'событие', 'события', 'событий')})"
        )
        print(
            f"  Минимальная нагрузка: {format_bucket(min_b, bucket_min, show_date)} "
            f"({fmt_int(min_val)} {plural_ru(min_val, 'событие', 'события', 'событий')})"
        )
        print(f"  Среднее за {bucket_min} мин: {avg_val:.1f}")

    print(f"\nПодозрительные промежутки (более {gap_min} мин без событий):")
    if not res["gaps"]:
        print("  не обнаружено")
    else:
        for g_start, g_end, g_mins in res["gaps"]:
            print(
                f"  {format_dt(g_start, show_date)} \u2013 {format_dt(g_end, show_date)} "
                f"({fmt_int(g_mins)} мин)"
            )

    print("\nСерии ошибок:")
    if not res["streaks"]:
        print("  не обнаружено")
    else:
        for s_start, s_end, s_cnt, s_codes in res["streaks"]:
            codes_part = ""
            if s_codes:
                codes_part = f" (code={', '.join(s_codes)})"
            print(
                f"  {format_dt(s_start, show_date)}\u2013{format_dt(s_end, show_date)}: "
                f"{fmt_int(s_cnt)} {plural_ru(s_cnt, 'ошибка', 'ошибки', 'ошибок')} подряд{codes_part} - ВОЗМОЖНЫЙ СБОЙ"
            )


def main():
    try:
        file_path, bucket_min, gap_min = parse_args(sys.argv[1:])
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(2)

    try:
        res = analyze_file(file_path, bucket_min, gap_min)
    except OSError as e:
        print(f"Ошибка: не удалось прочитать файл '{file_path}': {e}", file=sys.stderr)
        sys.exit(1)

    print_report(res, bucket_min, gap_min)


if __name__ == "__main__":
    main()

