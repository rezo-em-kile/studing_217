import sys

PRICES = {"o": 300, "V": 600, "D": 300}


def parse_time(s):
    parts = s.split(":")
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        raise ValueError(f"неверный формат времени '{s}' (ожидается ЧЧ:ММ)")
    if not (parts[0].isdigit() and parts[1].isdigit()):
        raise ValueError(f"время должно состоять из цифр '{s}'")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"некорректное время '{s}'")
    return h * 60 + m


def format_time(minutes):
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def load_hall(path):
    rows = []
    total_seats = 0
    with open(path, encoding="utf-8-sig") as f:
        for line_num, raw in enumerate(f, 1):
            line = raw.strip()
            if not line:
                continue
            for ch in line:
                if ch not in PRICES and ch != ".":
                    raise ValueError(
                        f"строка {line_num} схемы зала: недопустимый символ '{ch}'"
                    )
                if ch in PRICES:
                    total_seats += 1
            rows.append(line)

    if not rows or total_seats == 0:
        raise ValueError("схема зала не содержит ни одного посадочного места")
    return rows, total_seats


def update_expirations(bookings, current_time):
    for b in bookings:
        if b["status"] == "active" and current_time >= b["created_at"] + 10:
            b["status"] = "expired"
            b["expired_at"] = b["created_at"] + 10
            session = b["session"]
            session["occupied"].pop((b["row"], b["col"]), None)
