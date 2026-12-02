import re
import sys
from dataclasses import dataclass
from typing import Optional

SEAT_PRICES = {"o": 300, "V": 600, "D": 300}
CLOCK_RE = re.compile(r"^(\d{2}):(\d{2})$")


def _parse_hhmm(token: str) -> int:
    match = CLOCK_RE.match(token)
    if not match:
        raise ValueError(f"неверный формат времени '{token}'")
    hours = int(match.group(1))
    minutes = int(match.group(2))
    if hours > 23 or minutes > 59:
        raise ValueError(f"время '{token}' вне диапазона 00:00–23:59")
    return hours * 60 + minutes


def _format_hhmm(total_minutes: int) -> str:
    wrapped = total_minutes % (24 * 60)
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"


class HallLayout:
    def __init__(self, rows: list[str]) -> None:
        self.rows = rows
        self.max_cols = max((len(r) for r in rows), default=0)
        self.total_seats = sum(
            1 for r in rows for ch in r if ch in SEAT_PRICES
        )

    @classmethod
    def from_file(cls, path: str) -> "HallLayout":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw_lines = fh.readlines()
        except OSError as err:
            print(f"Ошибка: не удалось открыть файл зала '{path}': {err}", file=sys.stderr)
            sys.exit(1)

        cleaned_rows: list[str] = []
        for idx, raw in enumerate(raw_lines, start=1):
            if idx == 1 and raw.startswith("\ufeff"):
                raw = raw[1:]
            stripped = raw.strip()
            if not stripped:
                continue
            for ch in stripped:
                if ch not in SEAT_PRICES and ch != ".":
                    print(
                        f"Ошибка: недопустимый символ '{ch}' в схеме зала (ряд {len(cleaned_rows) + 1})",
                        file=sys.stderr,
                    )
                    sys.exit(1)
            cleaned_rows.append(stripped)

        if not cleaned_rows:
            print("Ошибка: файл схемы зала пуст", file=sys.stderr)
            sys.exit(1)

        layout = cls(cleaned_rows)
        if layout.total_seats == 0:
            print("Ошибка: в схеме зала нет ни одного посадочного места", file=sys.stderr)
            sys.exit(1)

        return layout

    def seat_price(self, row: int, seat: int) -> Optional[int]:
        if row < 1 or row > len(self.rows):
            return None
        row_str = self.rows[row - 1]
        if seat < 1 or seat > len(row_str):
            return None
        cell = row_str[seat - 1]
        return SEAT_PRICES.get(cell)

    def render_map(self, occupied: set[tuple[int, int]]) -> list[str]:
        label_width = len(f"Ряд {len(self.rows)}: ")
        header_cells = "".join(f"{col:<3}" for col in range(1, self.max_cols + 1)).rstrip()
        lines = [" " * label_width + header_cells]

        for r_idx, row_str in enumerate(self.rows, start=1):
            prefix = f"Ряд {r_idx}: ".ljust(label_width)
            cells: list[str] = []
            for c_idx, ch in enumerate(row_str, start=1):
                if ch == ".":
                    symbol = " "
                elif (r_idx, c_idx) in occupied:
                    symbol = "x"
                else:
                    symbol = ch
                cells.append(f"{symbol:<3}")
            lines.append(prefix + "".join(cells).rstrip())

        return lines


@dataclass
class ReservationTicket:
    ticket_id: int
    session_name: str
    customer: str
    row: int
    seat: int
    price: int
    booked_at: int
    state: str = "active"  # active | paid | cancelled
    cancelled_at: Optional[int] = None

    @property
    def expires_at(self) -> int:
        return self.booked_at + 10

    def is_holding_seat(self, now: int) -> bool:
        if self.state == "paid":
            return True
        if self.state == "active" and now < self.expires_at:
            return True
        return False

    def history_entry(self, now: int) -> str:
        if self.state == "paid":
            tag = "(оплачено)"
        elif self.state == "cancelled":
            assert self.cancelled_at is not None
            tag = f"(отменено в {_format_hhmm(self.cancelled_at)})"
        elif now >= self.expires_at:
            tag = f"(истекло в {_format_hhmm(self.expires_at)})"
        else:
            tag = "(активно)"

        return f"  {_format_hhmm(self.booked_at)} {self.customer} \u2192 ряд {self.row}, место {self.seat} {tag}"