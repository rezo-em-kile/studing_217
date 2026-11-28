import sys
import time

# Индексы полей узла: [ключ, значение, предыдущий_узел, следующий_узел]
KEY, VAL, PREV, NEXT = 0, 1, 2, 3


def hash_key(key, capacity):
    h = 0
    for ch in key:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return h % capacity


# Индексы полей узла, хэш-таблицы и кэша
KEY, VAL, PREV, NEXT = 0, 1, 2, 3
M_CAP, M_SIZE, M_BUCKETS = 0, 1, 2
C_LIMIT, C_MAP, C_HEAD, C_TAIL = 0, 1, 2, 3


def hash_key(key, capacity):
    h = 0
    for ch in key:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return h % capacity


def create_map(capacity=16):
    return [capacity, 0, [[] for _ in range(capacity)]]


def map_resize(hmap):
    old_buckets = hmap[M_BUCKETS]
    new_cap = hmap[M_CAP] * 2
    hmap[M_CAP] = new_cap
    hmap[M_BUCKETS] = [[] for _ in range(new_cap)]
    hmap[M_SIZE] = 0
    for bucket in old_buckets:
        for node in bucket:
            map_put(hmap, node)


def map_get(hmap, key):
    idx = hash_key(key, hmap[M_CAP])
    for node in hmap[M_BUCKETS][idx]:
        if node[KEY] == key:
            return node
    return None


def map_put(hmap, node):
    idx = hash_key(node[KEY], hmap[M_CAP])
    bucket = hmap[M_BUCKETS][idx]
    for i, existing in enumerate(bucket):
        if existing[KEY] == node[KEY]:
            bucket[i] = node
            return
    bucket.append(node)
    hmap[M_SIZE] += 1
    if hmap[M_SIZE] * 4 > hmap[M_CAP] * 3:
        map_resize(hmap)


def map_remove(hmap, key):
    idx = hash_key(key, hmap[M_CAP])
    bucket = hmap[M_BUCKETS][idx]
    for i, node in enumerate(bucket):
        if node[KEY] == key:
            bucket.pop(i)
            hmap[M_SIZE] -= 1
            return node
    return None


def create_cache(limit):
    head = [None, None, None, None]
    tail = [None, None, None, None]
    head[NEXT] = tail
    tail[PREV] = head
    return [limit, create_map(), head, tail]


def unlink_node(node):
    prev_n = node[PREV]
    next_n = node[NEXT]
    prev_n[NEXT] = next_n
    next_n[PREV] = prev_n


def add_front(cache, node):
    head = cache[C_HEAD]
    first = head[NEXT]
    node[PREV] = head
    node[NEXT] = first
    first[PREV] = node
    head[NEXT] = node


def cache_get(cache, key):
    node = map_get(cache[C_MAP], key)
    if node is None:
        return None
    unlink_node(node)
    add_front(cache, node)
    return node[VAL]


def cache_put(cache, key, val):
    hmap = cache[C_MAP]
    node = map_get(hmap, key)
    if node is not None:
        node[VAL] = val
        unlink_node(node)
        add_front(cache, node)
        return

    if hmap[M_SIZE] >= cache[C_LIMIT]:
        lru = cache[C_TAIL][PREV]
        unlink_node(lru)
        map_remove(hmap, lru[KEY])

    new_node = [key, val, None, None]
    add_front(cache, new_node)
    map_put(hmap, new_node)


def cache_delete(cache, key):
    node = map_remove(cache[C_MAP], key)
    if node is None:
        return False
    unlink_node(node)
    return True


def cache_list(cache):
    res = []
    curr = cache[C_HEAD][NEXT]
    tail = cache[C_TAIL]
    while curr is not tail:
        res.append(curr[KEY])
        curr = curr[NEXT]
    return res


def fmt_num(n):
    return f"{n:,}".replace(",", " ")


def parse_args(argv):
    catalog_path = None
    size = 1000
    delay = 0.0
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--size" or arg.startswith("--size="):
            if "=" in arg:
                _, val_str = arg.split("=", 1)
            else:
                val_str = argv[i + 1] if i + 1 < len(argv) else ""
                i += 1
            try:
                size = int(val_str)
            except ValueError:
                raise ValueError("параметр --size должен быть целым числом")
            if size <= 0:
                raise ValueError("параметр --size должен быть больше 0")
        elif arg == "--delay" or arg.startswith("--delay="):
            if "=" in arg:
                _, val_str = arg.split("=", 1)
            else:
                val_str = argv[i + 1] if i + 1 < len(argv) else ""
                i += 1
            try:
                delay = float(val_str)
            except ValueError:
                raise ValueError("параметр --delay должен быть числом")
            if not (delay >= 0.0) or delay == float("inf"):
                raise ValueError("параметр --delay должен быть неотрицательным числом")
        elif arg.startswith("-"):
            raise ValueError(f"неизвестный параметр '{arg}'")
        else:
            if catalog_path is not None:
                raise ValueError("указано слишком много позиционных аргументов")
            catalog_path = arg
        i += 1

    if catalog_path is None:
        raise ValueError("не указан файл каталога")
    return catalog_path, size, delay


def load_catalog(path):
    catalog = create_map()
    with open(path, encoding="utf-8") as f:
        for num, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if ";" not in line:
                raise ValueError(f"строка {num} каталога: отсутствует разделитель ';'")
            art, name = line.split(";", 1)
            art = art.strip()
            name = name.strip()
            if not art:
                raise ValueError(f"строка {num} каталога: пустой артикул")
            map_put(catalog, [art, name, None, None])
    return catalog


def main():
    try:
        catalog_path, size, delay = parse_args(sys.argv[1:])
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(2)

    try:
        catalog = load_catalog(catalog_path)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(1)

    cache = create_cache(size)
    sys.stdin.reconfigure(encoding="utf-8")

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue

        parts = line.split(None, 1)
        if len(parts) == 2:
            cmd, rest = parts
            rest = rest.strip()
        else:
            cmd, rest = parts.pop(), ""

        if cmd == "get":
            if not rest:
                print("ОШИБКА: не указан артикул для команды get")
                continue
            val = cache_get(cache, rest)
            if val is not None:
                print(f'{rest}: "{val}"')
            else:
                if delay > 0:
                    time.sleep(delay)
                node = map_get(catalog, rest)
                if node is not None:
                    cache_put(cache, rest, node[VAL])
                    print(f'{rest}: "{node[VAL]}"')
                else:
                    print(f"{rest}: [товар не найден]")

        elif cmd == "put":
            if ";" not in rest:
                print("ОШИБКА: неверный формат команды put (ожидается: артикул; товар)")
                continue
            art, name = rest.split(";", 1)
            art = art.strip()
            name = name.strip()
            if not art or not name:
                print("ОШИБКА: пустой артикул или название товара")
                continue
            cache_put(cache, art, name)
            print(f"{art}: сохранено")

        elif cmd == "del":
            if not rest:
                print("ОШИБКА: не указан артикул для команды del")
                continue
            if cache_delete(cache, rest):
                print(f"{rest}: удалено")
            else:
                print(f"{rest}: отсутствует в кэше")

        elif cmd == "list":
            if rest:
                print("ОШИБКА: команда list не принимает аргументов")
                continue
            keys = cache_list(cache)
            if not keys:
                print(f"Список (0 из {fmt_num(size)}): пусто")
            else:
                print(
                    f"Список ({fmt_num(len(keys))} из {fmt_num(size)}): {', '.join(keys)}"
                )

        else:
            print(f"ОШИБКА: неизвестная команда '{cmd}'")


if __name__ == "__main__":
    main()
