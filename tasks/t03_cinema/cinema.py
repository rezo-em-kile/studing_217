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
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            row_num = len(rows) + 1
            for ch in line:
                if ch not in PRICES and ch != ".":
                    raise ValueError(
                        f"ряд {row_num} схемы зала: недопустимый символ '{ch}'"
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


def main():
    if len(sys.argv) != 2:
        print("Ошибка: использование: python cinema.py ЗАЛ.txt", file=sys.stderr)
        sys.exit(2)

    try:
        hall_rows, total_seats = load_hall(sys.argv[1])
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(1)

    num_rows = len(hall_rows)
    max_cols = max(len(r) for r in hall_rows)
    label_width = len(f"Ряд {num_rows}: ")

    current_time = 0
    sessions = {}
    bookings = []

    sys.stdin.reconfigure(encoding="utf-8-sig")

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue

        parts = line.split(None, 1)
        cmd = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "time":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: ожидается формат 'time ЧЧ:ММ'")
                continue
            try:
                new_time = parse_time(tokens[0])
            except ValueError as e:
                print(f"ОШИБКА: {e}")
                continue
            if new_time < current_time:
                print(
                    f"ОШИБКА: время не может идти назад (текущее {format_time(current_time)})"
                )
                continue
            current_time = new_time
            update_expirations(bookings, current_time)
            print(f"Время: {format_time(current_time)}")

        elif cmd == "session":
            tokens = rest.split()
            if len(tokens) not in (1, 2):
                print("ОШИБКА: ожидается формат 'session ИМЯ [ЧЧ:ММ]'")
                continue
            name = tokens[0]
            if name in sessions:
                print(f"ОШИБКА: сеанс '{name}' уже существует")
                continue
            start_time = None
            if len(tokens) == 2:
                try:
                    start_time = parse_time(tokens[1])
                except ValueError as e:
                    print(f"ОШИБКА: {e}")
                    continue
            sessions[name] = {"start": start_time, "occupied": {}, "history": []}
            if start_time is None:
                print(f"Сеанс {name} добавлен")
            else:
                print(f"Сеанс {name} добавлен (начало в {format_time(start_time)})")

        elif cmd == "book":
            book_parts = rest.split(None, 2)
            if len(book_parts) < 3:
                print(
                    "ОШИБКА: ожидается формат 'book СЕАНС РЯД:МЕСТО[,РЯД:МЕСТО…] ИМЯ'"
                )
                continue
            sess_name, seats_spec, user = (
                book_parts[0],
                book_parts[1],
                book_parts[2].strip(),
            )
            if not user:
                print("ОШИБКА: не указано имя пользователя")
                continue
            if sess_name not in sessions:
                print(f"ОШИБКА: сеанс '{sess_name}' не найден")
                continue

            session = sessions[sess_name]
            if session["start"] is not None and current_time >= session["start"]:
                print(
                    f"ОШИБКА: бронирование на сеанс '{sess_name}' закрыто (начало в {format_time(session['start'])})"
                )
                continue

            seat_tokens = seats_spec.split(",")
            parsed_seats = []
            seen_in_request = set()
            error_msg = None

            for item in seat_tokens:
                coords = item.split(":")
                if len(coords) != 2 or not (
                    coords[0].isdigit() and coords[1].isdigit()
                ):
                    error_msg = f"некорректный формат места '{item}'"
                    break
                r, c = int(coords[0]), int(coords[1])
                if not (1 <= r <= num_rows and 1 <= c <= len(hall_rows[r - 1])):
                    error_msg = f"ряд {r}, место {c} не существует"
                    break
                cell_type = hall_rows[r - 1][c - 1]
                if cell_type == ".":
                    error_msg = f"ряд {r}, место {c} является проходом"
                    break
                if (r, c) in seen_in_request:
                    error_msg = f"ряд {r}, место {c} указано дважды"
                    break
                if (r, c) in session["occupied"]:
                    error_msg = f"ряд {r}, место {c} уже забронировано"
                    break
                seen_in_request.add((r, c))
                parsed_seats.append((r, c, PRICES[cell_type]))

            if error_msg is not None:
                print(f"ОШИБКА: {error_msg}")
                continue

            for r, c, price in parsed_seats:
                booking_id = len(bookings) + 1
                booking = {
                    "id": booking_id,
                    "user": user,
                    "sess_name": sess_name,
                    "session": session,
                    "row": r,
                    "col": c,
                    "price": price,
                    "created_at": current_time,
                    "status": "active",
                    "cancelled_at": None,
                    "expired_at": None,
                }
                bookings.append(booking)
                session["occupied"][(r, c)] = booking
                session["history"].append(booking)
                print(
                    f"Бронь {booking_id}: {user}, сеанс {sess_name}, ряд {r}, место {c}, {price} руб. - УСПЕШНО"
                )

        elif cmd == "pay":
            pay_parts = rest.split(None, 1)
            if len(pay_parts) < 2 or not pay_parts[0].isdigit():
                print("ОШИБКА: ожидается формат 'pay НОМЕР ИМЯ'")
                continue
            bid, user = int(pay_parts[0]), pay_parts[1].strip()
            if not (1 <= bid <= len(bookings)):
                print(f"ОШИБКА: бронь {bid} не найдена")
                continue
            b = bookings[bid - 1]
            if b["user"] != user:
                print(f"ОШИБКА: бронь {bid} принадлежит другому пользователю")
                continue
            if b["status"] == "expired":
                print(f"ОШИБКА: бронь {bid} уже истекла")
                continue
            if b["status"] == "cancelled":
                print(f"ОШИБКА: бронь {bid} отменена")
                continue
            if b["status"] == "paid":
                print(f"ОШИБКА: бронь {bid} уже оплачена")
                continue
            b["status"] = "paid"
            print(f"Бронь {bid} оплачена")

        elif cmd == "cancel":
            cancel_parts = rest.split(None, 1)
            if len(cancel_parts) < 2 or not cancel_parts[0].isdigit():
                print("ОШИБКА: ожидается формат 'cancel НОМЕР ИМЯ'")
                continue
            bid, user = int(cancel_parts[0]), cancel_parts[1].strip()
            if not (1 <= bid <= len(bookings)):
                print(f"ОШИБКА: бронь {bid} не найдена")
                continue
            b = bookings[bid - 1]
            if b["user"] != user:
                print(f"ОШИБКА: бронь {bid} принадлежит другому пользователю")
                continue
            if b["status"] == "expired":
                print(f"ОШИБКА: бронь {bid} уже истекла")
                continue
            if b["status"] == "cancelled":
                print(f"ОШИБКА: бронь {bid} уже отменена")
                continue
            b["status"] = "cancelled"
            b["cancelled_at"] = current_time
            b["session"]["occupied"].pop((b["row"], b["col"]), None)
            print(f"Бронь {bid} отменена")

        elif cmd == "show":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: ожидается формат 'show СЕАНС'")
                continue
            sess_name = tokens[0]
            if sess_name not in sessions:
                print(f"ОШИБКА: сеанс '{sess_name}' не найден")
                continue
            session = sessions[sess_name]
            header_cols = "".join(
                f"{col:<3}" for col in range(1, max_cols + 1)
            ).rstrip()
            print(" " * label_width + header_cols)
            for r_idx, row_str in enumerate(hall_rows, 1):
                prefix = f"Ряд {r_idx}: ".ljust(label_width)
                cells = []
                for c_idx, ch in enumerate(row_str, 1):
                    if (r_idx, c_idx) in session["occupied"]:
                        sym = "x"
                    elif ch == ".":
                        sym = " "
                    else:
                        sym = ch
                    cells.append(f"{sym:<3}")
                print(prefix + "".join(cells).rstrip())

        elif cmd == "free":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: ожидается формат 'free СЕАНС'")
                continue
            sess_name = tokens[0]
            if sess_name not in sessions:
                print(f"ОШИБКА: сеанс '{sess_name}' не найден")
                continue
            session = sessions[sess_name]
            free_count = total_seats - len(session["occupied"])
            print(f"Свободно мест: {free_count} из {total_seats}")

        elif cmd == "history":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: ожидается формат 'history СЕАНС'")
                continue
            sess_name = tokens[0]
            if sess_name not in sessions:
                print(f"ОШИБКА: сеанс '{sess_name}' не найден")
                continue
            history_list = sessions[sess_name]["history"]
            if not history_list:
                print("История пуста")
                continue
            for b in history_list:
                if b["status"] == "active":
                    st = "активно"
                elif b["status"] == "paid":
                    st = "оплачено"
                elif b["status"] == "cancelled":
                    st = f"отменено в {format_time(b['cancelled_at'])}"
                else:
                    st = f"истекло в {format_time(b['expired_at'])}"
                print(
                    f"  {format_time(b['created_at'])} {b['user']} \u2192 ряд {b['row']}, место {b['col']} ({st})"
                )

        else:
            print(f"ОШИБКА: неизвестная команда '{cmd}'")


if __name__ == "__main__":
    main()
