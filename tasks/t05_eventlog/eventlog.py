import argparse
import os
import re
import sys
from datetime import datetime, timedelta, timezone

TYPE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
TS_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})"
    r"(?:(Z)|([+-])(\d{2}):?(\d{2}))?$"
)
KV_RE = re.compile(r'(?:^|,)\s*([A-Za-z0-9_]+)\s*=\s*("([^"]*)"|([^,]*))')


class CliArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        sys.stderr.write(f"Ошибка: {message}\n")
        sys.exit(2)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = CliArgumentParser(add_help=False)
    parser.add_argument("filepath", nargs="?")
    parser.add_argument("--bucket", default="60")
    parser.add_argument("--gap", default="30")
    parser.add_argument("-h", "--help", action="store_true")
    args = parser.parse_args(argv)

    if args.help or not args.filepath:
        sys.stderr.write("Ошибка: не указан путь к файлу журнала.\n")
        sys.exit(2)

    try:
        bucket = int(args.bucket)
    except ValueError:
        sys.stderr.write("Ошибка: параметр --bucket должен быть целым числом.\n")
        sys.exit(2)

    if bucket <= 0 or 1440 % bucket != 0:
        sys.stderr.write(
            "Ошибка: --bucket должен быть положительным делителем 1440.\n"
        )
        sys.exit(2)

    try:
        gap = int(args.gap)
    except ValueError:
        sys.stderr.write("Ошибка: параметр --gap должен быть целым числом.\n")
        sys.exit(2)

    if gap < 0:
        sys.stderr.write("Ошибка: параметр --gap не может быть отрицательным.\n")
        sys.exit(2)

    args.bucket = bucket
    args.gap = gap
    return args
def parse_timestamp_utc(raw_ts: str) -> datetime | None:
    match = TS_RE.match(raw_ts.strip())
    if not match:
        return None
    (
        year_s,
        month_s,
        day_s,
        hour_s,
        minute_s,
        second_s,
        z_flag,
        sign,
        tz_h_s,
        tz_m_s,
    ) = match.groups()
    try:
        dt = datetime(
            int(year_s),
            int(month_s),
            int(day_s),
            int(hour_s),
            int(minute_s),
            int(second_s),
        )
    except ValueError:
        return None

    if z_flag:
        return dt.replace(tzinfo=timezone.utc)
    if sign:
        tz_h = int(tz_h_s)
        tz_m = int(tz_m_s)
        if tz_h > 14 or tz_m > 59:
            return None
        delta = timedelta(hours=tz_h, minutes=tz_m)
        if sign == "-":
            delta = -delta
        tz = timezone(delta)
        return dt.replace(tzinfo=tz).astimezone(timezone.utc)
    return dt.replace(tzinfo=timezone.utc)


def extract_codes(description: str) -> list[str]:
    codes: list[str] = []
    if not description:
        return codes
    for match in KV_RE.finditer(description):
        key, _, quoted_val, plain_val = match.groups()
        if key == "code":
            val = (
                quoted_val
                if quoted_val is not None
                else (plain_val.strip() if plain_val is not None else "")
            )
            if val:
                codes.append(val)
    return codes


def parse_line(raw_line: str) -> tuple[datetime, str, list[str]] | None:
    line = raw_line.strip()
    if not line:
        return None

    sep = None
    for candidate in ("|", ";", "\t"):
        if candidate in line:
            sep = candidate
            break
    if sep is None:
        return None

    for other in ("|", ";", "\t"):
        if other != sep and other in line:
            return None

    parts = line.split(sep)
    if len(parts) < 2 or len(parts) > 3:
        return None

    iter_parts = iter(parts)
    raw_ts = next(iter_parts).strip()
    raw_type = next(iter_parts).strip()
    raw_desc = next(iter_parts, "").strip()

    dt_utc = parse_timestamp_utc(raw_ts)
    if dt_utc is None:
        return None

    if not TYPE_RE.match(raw_type):
        return None

    event_type = raw_type.upper()
    codes = extract_codes(raw_desc)
    return dt_utc, event_type, codes
