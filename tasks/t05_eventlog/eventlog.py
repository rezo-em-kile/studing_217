import sys

sys.stdout.reconfigure(encoding="utf-8")

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"

# ---------- разбор аргументов ----------
args = sys.argv[1:]
path = ""
bucket = 60
gap = 30
bad = ""
i = 0
while i < len(args) and bad == "":
    a = args[i]
    if a == "--bucket" or a == "--gap" or a.startswith("--bucket=") or a.startswith("--gap="):
        if "=" in a:
            name = a.split("=", 1)[0]
            val = a.split("=", 1)[1]
        else:
            name = a
            if i + 1 >= len(args):
                bad = "не указано значение для " + a
                break
            i += 1
            val = args[i]
        okval = val != ""
        for c in val:
            if c not in DIGITS:
                okval = False
        if not okval:
            bad = "значение для " + name + " должно быть целым неотрицательным числом"
            break
        num = int(val)
        if name == "--bucket":
            if num < 1 or num > 1440 or 1440 % num != 0:
                bad = "--bucket: сутки должны делиться на значение без остатка"
                break
            bucket = num
        else:
            gap = num
    elif a.startswith("-") and len(a) > 1:
        bad = "неизвестный параметр " + a
    elif path != "":
        bad = "можно указать только один файл"
    else:
        path = a
    i += 1
if bad == "" and path == "":
    bad = "не указан файл"
if bad != "":
    print("Ошибка: " + bad, file=sys.stderr)
    print("Запуск: python eventlog.py ФАЙЛ [--bucket МИН] [--gap МИН]", file=sys.stderr)
    sys.exit(2)

try:
    f = open(path, "rb")
except OSError:
    print("Ошибка: не удалось открыть файл " + path, file=sys.stderr)
    sys.exit(1)

f.seek(0, 2)
size = f.tell()
f.seek(0)

# ---------- чтение потоком ----------
lineno = 0
total = 0
good = 0
broken = 0
brokenex = []
ooo = 0
types = {}
buckets = {}
mx = 0
gaps = []
series = []
runcount = 0
runfirst = 0
runlast = 0
runcodes = set()
mind = 0
maxd = 0
minb = 0
maxb = 0
dim = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

for raw in f:
    lineno += 1
    text = raw.decode("utf-8", errors="replace")
    if lineno == 1 and text.startswith("\ufeff"):
        text = text[1:]
    s = text.strip()
    if s == "":
        continue
    total += 1
    ok = True
    if len(s) < 19:
        ok = False
    if ok:
        for p in (0, 1, 2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18):
            if s[p] not in DIGITS:
                ok = False
        if s[4] != "-" or s[7] != "-" or s[10] not in " T" or s[13] != ":" or s[16] != ":":
            ok = False
    if ok:
        year = int(s[0:4])
        mon = int(s[5:7])
        day = int(s[8:10])
        hh = int(s[11:13])
        mm = int(s[14:16])
        ss = int(s[17:19])
        if year < 1 or mon < 1 or mon > 12 or hh > 23 or mm > 59 or ss > 59:
            ok = False
    if ok:
        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
        last = dim[mon - 1]
        if mon == 2 and leap:
            last = 29
        if day < 1 or day > last:
            ok = False
    # часовой пояс
    pos = 19
    offset = 0
    if ok and pos < len(s):
        c = s[pos]
        if c == "Z":
            pos += 1
        elif c == "+" or c == "-":
            tzh = s[pos + 1:pos + 3]
            if len(tzh) == 2 and tzh[0] in DIGITS and tzh[1] in DIGITS:
                if s[pos + 3:pos + 4] == ":":
                    tzm = s[pos + 4:pos + 6]
                    endpos = pos + 6
                else:
                    tzm = s[pos + 3:pos + 5]
                    endpos = pos + 5
                if len(tzm) == 2 and tzm[0] in DIGITS and tzm[1] in DIGITS and int(tzh) <= 14 and int(tzm) <= 59:
                    offset = int(tzh) * 3600 + int(tzm) * 60
                    if c == "-":
                        offset = -offset
                    pos = endpos
                else:
                    ok = False
            else:
                ok = False
    # разделители, тип, описание
    kind = ""
    desc = ""
    if ok:
        rest = s[pos:]
        n = len(rest)
        k = 0
        while k < n and rest[k] in " \t":
            k += 1
        sep = ""
        if k < n and rest[k] in "|;":
            sep = rest[k]
            k += 1
        elif "\t" in rest[:k]:
            sep = "\t"
        else:
            ok = False
    if ok:
        while k < n and rest[k] in " \t":
            k += 1
        if k >= n or rest[k] not in LETTERS:
            ok = False
    if ok:
        e = k + 1
        while e < n and (rest[e] in LETTERS or rest[e] in DIGITS or rest[e] == "_"):
            e += 1
        kind = rest[k:e].upper()
        k = e
        while k < n and rest[k] in " \t":
            k += 1
        if k < n:
            if sep != "\t" and rest[k] == sep:
                desc = rest[k + 1:].strip()
            elif sep == "\t" and "\t" in rest[e:k]:
                desc = rest[k:].strip()
            else:
                ok = False
    if not ok:
        broken += 1
        if len(brokenex) < 10:
            brokenex.append("  строка " + str(lineno) + ": " + text.rstrip("\r\n"))
        continue

    # время события в секундах от 1970-01-01 (UTC)
    y = year
    if mon <= 2:
        y -= 1
    era = y // 400
    yoe = y - era * 400
    if mon > 2:
        mp = mon - 3
    else:
        mp = mon + 9
    doy = (153 * mp + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    days = era * 146097 + doe - 719468
    t = days * 86400 + hh * 3600 + mm * 60 + ss - offset

    # порядок, промежутки
    if good == 0:
        mx = t
        mind = t // 86400
        maxd = mind
        minb = t // (bucket * 60)
        maxb = minb
    else:
        if t < mx:
            ooo += 1
        else:
            if t - mx > gap * 60:
                gaps.append((mx, t))
            mx = t
        if t // 86400 < mind:
            mind = t // 86400
        if t // 86400 > maxd:
            maxd = t // 86400
        if t // (bucket * 60) < minb:
            minb = t // (bucket * 60)
        if t // (bucket * 60) > maxb:
            maxb = t // (bucket * 60)
    good += 1

    # типы и интервалы
    types[kind] = types.get(kind, 0) + 1
    bk = t // (bucket * 60)
    buckets[bk] = buckets.get(bk, 0) + 1

    # серии ошибок
    if kind == "ERROR":
        if runcount == 0:
            runfirst = t
            runcodes = set()
        runcount += 1
        runlast = t
        parts = []
        cur = ""
        quote = ""
        for ch in desc:
            if quote != "":
                cur += ch
                if ch == quote:
                    quote = ""
            elif (ch == '"' or ch == "'") and cur.strip() != "" and cur.strip()[-1] == "=":
                quote = ch
                cur += ch
            elif ch == ",":
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        parts.append(cur)
        for part in parts:
            if "=" in part:
                key = part.split("=", 1)[0].strip()
                val = part.split("=", 1)[1].strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    val = val[1:-1]
                if key == "code" and val != "":
                    runcodes.add(val)
    else:
        if runcount >= 3:
            series.append((runfirst, runlast, sorted(runcodes), runcount))
        runcount = 0

f.close()
if runcount >= 3:
    series.append((runfirst, runlast, sorted(runcodes), runcount))

# ---------- подготовка времён для вывода ----------
need = []
for g in gaps:
    need.append(g[0])
    need.append(g[1])
for sr in series:
    need.append(sr[0])
    need.append(sr[1])
maxkey = 0
maxcnt = 0
minkey = 0
mincnt = 0
if good > 0:
    first = True
    for key in buckets:
        if first or buckets[key] > maxcnt or (buckets[key] == maxcnt and key < maxkey):
            maxkey = key
            maxcnt = buckets[key]
            first = False
    first = True
    for key in range(minb, maxb + 1):
        cnt = buckets.get(key, 0)
        if first or cnt < mincnt:
            minkey = key
            mincnt = cnt
            first = False
    need.append(maxkey * bucket * 60)
    need.append(maxkey * bucket * 60 + bucket * 60)
    need.append(minkey * bucket * 60)
    need.append(minkey * bucket * 60 + bucket * 60)

dstr = []
tstr = []
for t in need:
    dd = t // 86400
    sec = t % 86400
    z = dd + 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    if mp < 10:
        m = mp + 3
    else:
        m = mp - 9
    if m <= 2:
        y += 1
    dstr.append("%04d-%02d-%02d" % (y, m, d))
    tstr.append("%02d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60))
multi = good > 0 and mind != maxd
pref = []
for k in range(len(need)):
    if multi:
        pref.append(dstr[k] + " ")
    else:
        pref.append("")

# ---------- размер ----------
if size < 1024:
    sizetext = str(size) + " Б"
elif size < 1024 * 1024:
    sizetext = "%.1f КБ" % (size / 1024)
else:
    sizetext = "%.1f МБ" % (size / (1024 * 1024))

# ---------- отчёт ----------
shortname = path.replace("\\", "/").split("/")[-1]
out = []
out.append("Отчёт по файлу " + shortname + ":")
out.append("  Размер файла: " + sizetext)
out.append("  Всего строк: " + format(total, ",").replace(",", " "))
out.append("  Успешно разобрано: " + format(good, ",").replace(",", " "))
if broken == 0:
    out.append("  Битых строк: 0")
else:
    out.append("  Битых строк: " + format(broken, ",").replace(",", " ") + " (пропущены)")
if ooo > 0:
    out.append("  Записано не по порядку времени: " + format(ooo, ",").replace(",", " "))
out.append("")
if broken > 0:
    out.append("Примеры битых строк:")
    for x in brokenex:
        out.append(x)
    out.append("")

out.append("Статистика по типам событий:")
if good == 0:
    out.append("  нет событий")
else:
    namewidth = 0
    cntwidth = 0
    for kind in types:
        if len(kind) > namewidth:
            namewidth = len(kind)
        w = len(format(types[kind], ",").replace(",", " "))
        if w > cntwidth:
            cntwidth = w
    for kind in types:
        cnttext = format(types[kind], ",").replace(",", " ")
        out.append("  " + kind.ljust(namewidth + 2) + ": " + cnttext.rjust(cntwidth) +
                   " (%.1f%%)" % (types[kind] * 100 / good))
out.append("")

out.append("Пики активности:")
if good == 0:
    out.append("  нет данных")
else:
    base = len(need) - 4
    for label, shift, cnt in (("Максимальная", 0, maxcnt), ("Минимальная", 2, mincnt)):
        r10 = cnt % 10
        r100 = cnt % 100
        word = "событий"
        if r10 == 1 and r100 != 11:
            word = "событие"
        elif 2 <= r10 <= 4 and not (12 <= r100 <= 14):
            word = "события"
        out.append("  " + label + " нагрузка: " + pref[base + shift] + tstr[base + shift][:5] + "–" +
                   tstr[base + shift + 1][:5] + " (" + format(cnt, ",").replace(",", " ") + " " + word + ")")
    out.append("  Среднее за " + str(bucket) + " мин: %.1f" % (good / (maxb - minb + 1)))
out.append("")

out.append("Подозрительные промежутки (более " + str(gap) + " мин без событий):")
if len(gaps) == 0:
    out.append("  не обнаружено")
for k in range(len(gaps)):
    out.append("  " + pref[2 * k] + tstr[2 * k] + " – " + pref[2 * k + 1] + tstr[2 * k + 1] +
               " (" + str((gaps[k][1] - gaps[k][0]) // 60) + " мин)")
out.append("")

out.append("Серии ошибок:")
if len(series) == 0:
    out.append("  не обнаружено")
for k in range(len(series)):
    cnt = series[k][3]
    r10 = cnt % 10
    r100 = cnt % 100
    word = "ошибок"
    if r10 == 1 and r100 != 11:
        word = "ошибка"
    elif 2 <= r10 <= 4 and not (12 <= r100 <= 14):
        word = "ошибки"
    a = 2 * len(gaps) + 2 * k
    line = "  " + pref[a] + tstr[a] + "–" + pref[a + 1] + tstr[a + 1] + ": " + \
           format(cnt, ",").replace(",", " ") + " " + word + " подряд"
    if len(series[k][2]) > 0:
        line += " (code=" + ", ".join(series[k][2]) + ")"
    line += " - ВОЗМОЖНЫЙ СБОЙ"
    out.append(line)

print("\n".join(out))
