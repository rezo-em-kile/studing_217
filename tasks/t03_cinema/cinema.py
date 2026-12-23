#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys

PRICES = {"o": 300, "V": 600, "D": 300}
VALID = {"o", "V", "D", "."}


def to_min(t):
    p = t.split(":")
    if len(p) != 2 or len(p[0]) != 2 or len(p[1]) != 2 or not (p[0].isdigit() and p[1].isdigit()):
        return None
    h, m = int(p[0]), int(p[1])
    return h * 60 + m if 0 <= h <= 23 and 0 <= m <= 59 else None


def to_str(m):
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def fail(msg, code=1):
    print(f"Ошибка: {msg}", file=sys.stderr)
    sys.exit(code)


def main():
    if len(sys.argv) != 2:
        fail("неверные аргументы командной строки", 2)
    path = sys.argv[1]
    if not os.path.isfile(path):
        fail(f"файл {path} не найден")
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except OSError:
        fail(f"не удалось прочитать файл {path}")

    hall = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if any(c not in VALID for c in s):
            fail(f"недопустимый символ в схеме зала (ряд {idx})")
        hall.append(s)

    total = sum(c in PRICES for r in hall for c in r)
    if total == 0:
        fail("в зале нет ни одного места")

    now = 0
    sessions = {}
    bookings = {}
    nid = 1

    def expire(t):
        for b in bookings.values():
            if b["st"] == "active" and t >= b["t"] + 10:
                b["st"] = "expired"
                b["end"] = b["t"] + 10
                sessions[b["ses"]]["occ"].pop((b["r"], b["s"]), None)

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        parts = line.split(maxsplit=1)
        cmd = parts[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "time":
            t = to_min(arg) if len(arg.split()) == 1 else None
            if t is None:
                print("ОШИБКА: некорректное время")
            elif t < now:
                print("ОШИБКА: нельзя идти назад")
            else:
                expire(t)
                now = t
                print(f"Время: {to_str(now)}")

        elif cmd == "session":
            p = arg.split()
            if len(p) not in (1, 2) or p[0] in sessions:
                print("ОШИБКА: некорректный сеанс")
                continue
            st = to_min(p[1]) if len(p) == 2 else None
            if len(p) == 2 and st is None:
                print("ОШИБКА: некорректное время")
                continue
            sessions[p[0]] = {"start": st, "occ": {}, "log": []}
            tail = f" (начало в {to_str(st)})" if st is not None else ""
            print(f"Сеанс {p[0]} добавлен{tail}")

        elif cmd == "book":
            p = arg.split(maxsplit=2)
            if len(p) < 3 or not p[2].strip():
                print("ОШИБКА: неверный формат")
                continue
            sname, raw_s, user = p[0], p[1], p[2].strip()
            if sname not in sessions:
                print("ОШИБКА: сеанс не найден")
                continue
            ses = sessions[sname]
            if ses["start"] is not None and now >= ses["start"]:
                print("ОШИБКА: сеанс уже начался")
                continue

            plan = []
            seen = set()
            ok = True
            for item in raw_s.split(","):
                rc = item.split(":")
                if len(rc) != 2 or not (rc[0].isdigit() and rc[1].isdigit()):
                    print("ОШИБКА: некорректное место")
                    ok = False
                    break
                r, s = int(rc[0]), int(rc[1])
                if (r, s) in seen or not (1 <= r <= len(hall) and 1 <= s <= len(hall[r - 1])):
                    print("ОШИБКА: место недоступно")
                    ok = False
                    break
                c = hall[r - 1][s - 1]
                if c == ".":
                    print("ОШИБКА: это проход")
                    ok = False
                    break
                if (r, s) in ses["occ"]:
                    print(f"ОШИБКА: ряд {r}, место {s} уже забронировано")
                    ok = False
                    break
                seen.add((r, s))
                plan.append((r, s, PRICES[c]))

            if ok:
                for r, s, pr in plan:
                    b = {"id": nid, "ses": sname, "r": r, "s": s, "u": user, "t": now, "st": "active", "end": None}
                    bookings[nid] = b
                    ses["occ"][(r, s)] = nid
                    ses["log"].append(b)
                    print(f"Бронь {nid}: {user}, сеанс {sname}, ряд {r}, место {s}, {pr} руб. - УСПЕШНО")
                    nid += 1

        elif cmd == "pay":
            p = arg.split(maxsplit=1)
            if len(p) < 2 or not p[0].isdigit():
                print("ОШИБКА: неверный формат")
                continue
            bid, user = int(p[0]), p[1].strip()
            b = bookings.get(bid)
            if not b or b["u"] != user or b["st"] != "active":
                print("ОШИБКА: нельзя оплатить бронь")
            else:
                b["st"] = "paid"
                print(f"Бронь {bid} оплачена")

        elif cmd == "cancel":
            p = arg.split(maxsplit=1)
            if len(p) < 2 or not p[0].isdigit():
                print("ОШИБКА: неверный формат")
                continue
            bid, user = int(p[0]), p[1].strip()
            b = bookings.get(bid)
            if not b or b["u"] != user or b["st"] not in ("active", "paid"):
                print("ОШИБКА: нельзя отменить бронь")
            else:
                b["st"] = "canceled"
                b["end"] = now
                sessions[b["ses"]]["occ"].pop((b["r"], b["s"]), None)
                print(f"Бронь {bid} отменена")

        elif cmd == "show":
            if arg not in sessions:
                print("ОШИБКА: сеанс не найден")
                continue
            ses = sessions[arg]
            cols = max(len(r) for r in hall)
            w = len(f"Ряд {len(hall)}:")
            print(" " * (w + 1) + "".join(f"{c:<3}" for c in range(1, cols + 1)).rstrip())
            for i, row in enumerate(hall, 1):
                lbl = f"Ряд {i}:".ljust(w)
                cells = "".join(
                    f"{'x' if (i, j) in ses['occ'] else (' ' if ch == '.' else ch):<3}"
                    for j, ch in enumerate(row, 1)
                ).rstrip()
                print(f"{lbl} {cells}")

        elif cmd == "free":
            if arg not in sessions:
                print("ОШИБКА: сеанс не найден")
            else:
                print(f"Свободно мест: {total - len(sessions[arg]['occ'])} из {total}")

        elif cmd == "history":
            if arg not in sessions:
                print("ОШИБКА: сеанс не найден")
                continue
            log = sessions[arg]["log"]
            if not log:
                print("История пуста")
                continue
            for b in log:
                st = {"active": "(активно)", "paid": "(оплачено)"}.get(b["st"])
                if not st:
                    word = "отменено" if b["st"] == "canceled" else "истекло"
                    st = f"({word} в {to_str(b['end'])})"
                print(f"  {to_str(b['t'])} {b['u']} → ряд {b['r']}, место {b['s']} {st}")

        else:
            print("ОШИБКА: неизвестная команда")


if __name__ == "__main__":
    main()
# Задача 3: система бронирования мест в кинотеатре

# Уточнение: проверка времени и статусов брони
