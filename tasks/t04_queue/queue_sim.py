from collections import deque
import heapq
import math
import random
import sys


def error_cli(message: str) -> None:
    print(f"Ошибка: {message}", file=sys.stderr)
    sys.exit(2)


def error_input(message: str) -> None:
    print(f"Ошибка: {message}", file=sys.stderr)
    sys.exit(1)


def read_non_negative_int(raw: str, option_name: str) -> int:
    if not raw or not raw.isdigit():
        error_cli(f"некорректное целое число для {option_name}: {raw!r}")
    return int(raw)


def read_float_param(raw: str, option_name: str, allow_zero: bool = False) -> float:
    try:
        value = float(raw)
    except ValueError:
        error_cli(f"некорректное число для {option_name}: {raw!r}")
    if not math.isfinite(value):
        error_cli(f"недопустимое значение для {option_name}: {raw!r}")
    if allow_zero:
        if value < 0:
            error_cli(f"параметр {option_name} не может быть отрицательным: {raw!r}")
    else:
        if value <= 0:
            error_cli(f"параметр {option_name} должен быть больше нуля: {raw!r}")
    return value


def parse_arguments(args: list[str]) -> dict:
    valid_flags = {"--cashiers", "--max-queue", "--close", "--seed", "--minutes", "--interval", "--service"}
    parsed = {}
    idx = 0
    while idx < len(args):
        token = args[idx]
        if not token.startswith("--"):
            error_cli(f"неизвестный аргумент: {token}")
        if token not in valid_flags:
            error_cli(f"неизвестный параметр: {token}")
        if token in parsed:
            error_cli(f"дублирующийся параметр: {token}")
        if idx + 1 >= len(args):
            error_cli(f"не указано значение для {token}")
        parsed[token] = args[idx + 1]
        idx += 2

    random_mode = "--seed" in parsed
    if random_mode and "--close" in parsed:
        error_cli("параметр --close несовместим с --seed")
    if not random_mode:
        for flag in ("--minutes", "--interval", "--service"):
            if flag in parsed:
                error_cli(f"параметр {flag} используется только вместе с --seed")

    cashiers = read_non_negative_int(parsed["--cashiers"], "--cashiers") if "--cashiers" in parsed else 3
    if "--max-queue" in parsed:
        raw_mq = parsed["--max-queue"]
        max_queue = None if raw_mq == "none" else read_non_negative_int(raw_mq, "--max-queue")
    else:
        max_queue = 10

    if random_mode:
        try:
            seed = int(parsed["--seed"])
        except ValueError:
            error_cli(f"некорректное зерно --seed: {parsed['--seed']!r}")
        minutes = read_float_param(parsed["--minutes"], "--minutes", allow_zero=True) if "--minutes" in parsed else 720.0
        interval = read_float_param(parsed["--interval"], "--interval", allow_zero=False) if "--interval" in parsed else 0.5
        if "--service" in parsed:
            srv_str = parsed["--service"]
            bounds = srv_str.split("-")
            if len(bounds) != 2 or not bounds[0] or not bounds[1]:
                error_cli(f"неверный формат диапазона --service: {srv_str!r}")
            srv_min = read_float_param(bounds[0], "--service", allow_zero=False)
            srv_max = read_float_param(bounds[1], "--service", allow_zero=False)
            if srv_min > srv_max:
                error_cli(f"нижняя граница --service больше верхней: {srv_str!r}")
        else:
            srv_min, srv_max = 2.0, 5.0
        return {
            "random": True, "cashiers": cashiers, "max_queue": max_queue,
            "seed": seed, "minutes": minutes, "interval": interval,
            "srv_min": srv_min, "srv_max": srv_max, "close": minutes,
        }

    close_time = read_float_param(parsed["--close"], "--close", allow_zero=True) if "--close" in parsed else None
    return {"random": False, "cashiers": cashiers, "max_queue": max_queue, "close": close_time}


def load_customers_from_stdin() -> list[tuple[float, float]]:
    records = []
    for line_num, line in enumerate(sys.stdin, start=1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        fields = text.split()
        if len(fields) != 2:
            error_input(f"строка {line_num}: требуется два числа")
        try:
            arrival, service = float(fields[0]), float(fields[1])
        except ValueError:
            error_input(f"строка {line_num}: невозможно прочитать число")
        if not (math.isfinite(arrival) and math.isfinite(service)):
            error_input(f"строка {line_num}: некорректное числовое значение")
        if arrival < 0:
            error_input(f"строка {line_num}: отрицательное время прихода")
        if service <= 0:
            error_input(f"строка {line_num}: время обслуживания должно быть положительным")
        records.append((arrival, service))
    return records
def generate_stream(seed: int, minutes: float, interval: float, srv_min: float, srv_max: float) -> list[tuple[float, float]]:
    gen = random.Random(seed)
    stream = []
    current_t = 0.0
    while True:
        current_t += gen.expovariate(1.0 / interval)
        if current_t >= minutes:
            break
        service_t = gen.uniform(srv_min, srv_max)
        stream.append((current_t, service_t))
    return stream


def format_thousands(number: int) -> str:
    return f"{number:,}".replace(",", " ")


def word_people(count: int) -> str:
    last_two, last_one = count % 100, count % 10
    if 11 <= last_two <= 14:
        return "человек"
    if last_one in (2, 3, 4):
        return "человека"
    return "человек"


def word_customers(count: int) -> str:
    last_two, last_one = count % 100, count % 10
    if 11 <= last_two <= 14:
        return "покупателей"
    if last_one == 1:
        return "покупателя"
    return "покупателей"


def run_simulation(customers: list[tuple[float, float]], cashiers_count: int, max_queue: int | None, close_time: float | None) -> dict:
    filtered = []
    for order, (arrival, service) in enumerate(customers):
        if close_time is not None and arrival >= close_time:
            continue
        filtered.append((arrival, order, service))
    filtered.sort()

    idle_cashiers = list(range(cashiers_count))
    heapq.heapify(idle_cashiers)
    active_cashiers: list[tuple[float, int]] = []
    waiting_line: deque[tuple[float, float]] = deque()

    served_per_cashier = [0] * cashiers_count
    work_time_per_cashier = [0.0] * cashiers_count

    arrived_total = len(filtered)
    served_total = 0
    left_total = 0
    wait_sum = 0.0
    wait_max = 0.0
    wait_min = math.inf
    service_sum = 0.0
    queue_peak = 0
    latest_finish = 0.0

    def process_departures(until_time: float) -> None:
        nonlocal served_total, wait_sum, wait_max, wait_min, service_sum, latest_finish
        while active_cashiers and active_cashiers[0][0] <= until_time:
            done_time, c_idx = heapq.heappop(active_cashiers)
            heapq.heappush(idle_cashiers, c_idx)
            while waiting_line and idle_cashiers:
                next_c = heapq.heappop(idle_cashiers)
                q_arrival, q_service = waiting_line.popleft()
                wait = done_time - q_arrival
                wait_sum += wait
                if wait > wait_max:
                    wait_max = wait
                if wait < wait_min:
                    wait_min = wait
                served_total += 1
                service_sum += q_service
                served_per_cashier[next_c] += 1
                work_time_per_cashier[next_c] += q_service
                end_time = done_time + q_service
                if end_time > latest_finish:
                    latest_finish = end_time
                heapq.heappush(active_cashiers, (end_time, next_c))
    for arrival, _, service in filtered:
        process_departures(arrival)
        if idle_cashiers:
            c_idx = heapq.heappop(idle_cashiers)
            if 0.0 > wait_max:
                wait_max = 0.0
            if 0.0 < wait_min:
                wait_min = 0.0
            served_total += 1
            service_sum += service
            served_per_cashier[c_idx] += 1
            work_time_per_cashier[c_idx] += service
            end_time = arrival + service
            if end_time > latest_finish:
                latest_finish = end_time
            heapq.heappush(active_cashiers, (end_time, c_idx))
        elif cashiers_count > 0 and (max_queue is None or len(waiting_line) < max_queue):
            waiting_line.append((arrival, service))
            if len(waiting_line) > queue_peak:
                queue_peak = len(waiting_line)
        else:
            left_total += 1

    process_departures(math.inf)

    if served_total == 0:
        avg_wait = 0.0
        wait_max = 0.0
        wait_min = 0.0
        avg_service = 0.0
    else:
        avg_wait = wait_sum / served_total
        avg_service = service_sum / served_total

    total_duration = max(close_time or 0.0, latest_finish)

    return {
        "arrived": arrived_total, "served": served_total, "balked": left_total,
        "avg_wait": avg_wait, "max_wait": wait_max, "min_wait": wait_min,
        "max_queue": queue_peak, "avg_service": avg_service,
        "cashiers_count": cashiers_count, "served_per_cashier": served_per_cashier,
        "work_time_per_cashier": work_time_per_cashier, "duration": total_duration,
    }


def build_report(stats: dict, seed: int | None = None) -> str:
    title = f"Результаты симуляции (семя: {seed}):" if seed is not None else "Результаты симуляции:"
    output = [
        title, "",
        "Общая статистика:",
        f"  Всего пришло покупателей: {format_thousands(stats['arrived'])}",
        f"  Обслужено покупателей: {format_thousands(stats['served'])}",
        f"  Ушло из-за длинной очереди: {format_thousands(stats['balked'])}",
        "",
        "Время ожидания:",
        f"  Среднее время ожидания: {stats['avg_wait']:.1f} мин",
        f"  Максимальное время ожидания: {stats['max_wait']:.1f} мин",
        f"  Минимальное время ожидания: {stats['min_wait']:.1f} мин",
        "",
        "Очередь:",
        f"  Максимальная длина очереди: {format_thousands(stats['max_queue'])} {word_people(stats['max_queue'])}",
        f"  Среднее время обслуживания: {stats['avg_service']:.1f} мин на покупателя",
        "",
        "Загрузка кассиров:",
    ]
    if stats["cashiers_count"] == 0:
        output.append("  кассиров нет")
    else:
        dur = stats["duration"]
        for i in range(stats["cashiers_count"]):
            served_cnt = stats["served_per_cashier"][i]
            load_pct = (stats["work_time_per_cashier"][i] / dur * 100.0) if dur > 0 else 0.0
            output.append(
                f"  Кассир {i + 1}: обслужил {format_thousands(served_cnt)} {word_customers(served_cnt)}, загрузка {load_pct:.0f}%"
            )
    return "\n".join(output)


def main() -> None:
    config = parse_arguments(sys.argv[1:])
    if config["random"]:
        customers = generate_stream(config["seed"], config["minutes"], config["interval"], config["srv_min"], config["srv_max"])
        stats = run_simulation(customers, config["cashiers"], config["max_queue"], config["close"])
        print(build_report(stats, seed=config["seed"]))
    else:
        customers = load_customers_from_stdin()
        stats = run_simulation(customers, config["cashiers"], config["max_queue"], config["close"])
        print(build_report(stats, seed=None))


if __name__ == "__main__":
    main()
