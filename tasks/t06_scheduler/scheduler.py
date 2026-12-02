import sys
import json
import heapq

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
sys.stdin.reconfigure(encoding="utf-8", errors="replace")

DIGITS = "0123456789"
WAIT = "ожидает"
DONE = "выполнена"
FAIL = "провалена"

deps = {}
titles = {}
status = {}
deadline = {}
args = sys.argv[1:]

# ---------- режим 1: файл со списком задач ----------
if len(args) > 1:
    print("Ошибка: ожидается один файл: python scheduler.py tasks.txt", file=sys.stderr)
    sys.exit(2)
if len(args) == 1:
    try:
        fl = open(args[0], encoding="utf-8-sig")
        rows = fl.read().split("\n")
        fl.close()
    except (OSError, UnicodeDecodeError):
        print("Ошибка: не удалось прочитать файл " + args[0], file=sys.stderr)
        sys.exit(1)
    for num in range(len(rows)):
        line = rows[num].strip()
        if line == "" or line[0] == "#":
            continue
        bad = ""
        name = ""
        title = ""
        depstext = ""
        if line[:6].lower() != "задача":
            bad = "строка должна начинаться со слова «Задача»"
        rest = line[6:]
        if bad == "" and (rest == "" or (rest[0] not in " \t:")):
            bad = "после слова «Задача» ожидается имя задачи"
        colon = -1
        if bad == "":
            for c in range(len(rest)):
                if rest[c] == ":" and rest[c + 1:].lstrip()[:1] == '"' and colon == -1:
                    colon = c
            if colon == -1:
                bad = 'ожидается «ИМЯ: "название"»'
        if bad == "":
            name = rest[:colon].strip()
            if name == "":
                bad = "пустое имя задачи"
            elif " " in name or "\t" in name or "," in name:
                bad = "имя задачи не должно содержать пробелов и запятых"
        if bad == "":
            after = rest[colon + 1:].lstrip()
            closed = -1
            for p in range(1, len(after)):
                if after[p] == '"' and closed == -1:
                    tail = after[p + 1:].strip()
                    if tail[:1] == "-":
                        tail = tail[1:].lstrip()
                        if tail[:7].lower() == "зависит":
                            tail = tail[7:]
                            tails = tail.lstrip()
                            if len(tails) < len(tail) and tails[:2].lower() == "от":
                                tails = tails[2:].lstrip()
                                if tails[:1] == ":":
                                    closed = p
                                    depstext = tails[1:].strip()
            if closed == -1:
                bad = "ожидается название в кавычках, затем «- зависит от: ...»"
            else:
                title = after[1:closed]
        newdeps = []
        if bad == "" and depstext != "-" and depstext != "":
            for piece in depstext.split(","):
                piece = piece.strip()
                if piece == "":
                    bad = "пустое имя в списке зависимостей"
                elif " " in piece or "\t" in piece:
                    bad = "имя зависимости не должно содержать пробелов"
                elif piece not in newdeps:
                    newdeps.append(piece)
        if bad == "" and name in deps:
            bad = "задача " + name + " уже описана"
        if bad != "":
            print("Ошибка: строка " + str(num + 1) + ": " + bad, file=sys.stderr)
            sys.exit(1)
        deps[name] = newdeps
        titles[name] = title
        status[name] = WAIT
        deadline[name] = ""
    for t in deps:
        for d in deps[t]:
            if d not in deps:
                print("Ошибка: задача " + t + " зависит от несуществующей задачи " + d, file=sys.stderr)
                sys.exit(1)
    source = ["plan"]
    filemode = True
else:
    source = sys.stdin
    filemode = False

# ---------- главный цикл: команды ----------
blocked = set()
for raw in source:
    parts = raw.split()
    if len(parts) == 0:
        continue
    cmd = parts[0]
    origcmd = cmd
    if (cmd == "order" or cmd == "stages" or cmd == "plan" or cmd == "ready") and len(parts) > 1:
        cmd = "badargs"
    out = ""
    flag = ""
    mutated = False
    before = blocked

    # топологический порядок и этапы
    if cmd == "order" or cmd == "stages" or cmd == "plan":
        indeg = {}
        users = {}
        for t in deps:
            indeg[t] = len(deps[t])
            users[t] = []
        for t in deps:
            for d in deps[t]:
                users[d].append(t)
        heap = []
        for t in deps:
            if indeg[t] == 0:
                heap.append(t)
        heapq.heapify(heap)
        ordlist = []
        stage = {}
        while heap:
            t = heapq.heappop(heap)
            ordlist.append(t)
            st = 1
            for d in deps[t]:
                if stage[d] + 1 > st:
                    st = stage[d] + 1
            stage[t] = st
            for u in users[t]:
                indeg[u] -= 1
                if indeg[u] == 0:
                    heapq.heappush(heap, u)
        stagelines = []
        if len(ordlist) == len(deps):
            groups = {}
            maxstage = 0
            for t in ordlist:
                if stage[t] not in groups:
                    groups[stage[t]] = []
                groups[stage[t]].append(t)
                if stage[t] > maxstage:
                    maxstage = stage[t]
            for k in range(1, maxstage + 1):
                groups[k].sort()
                stagelines.append("Этап " + str(k) + ": [" + ", ".join(groups[k]) + "]")

    if cmd == "plan" or cmd == "order" or cmd == "stages":
        if len(ordlist) < len(deps):
            # цикл: идём по зависимостям внутри нерешённых задач
            left = set()
            first = ""
            for t in deps:
                if t not in stage:
                    left.add(t)
                    if first == "":
                        first = t
            path = [first]
            pos = {first: 0}
            cur = first
            chain = []
            while len(chain) == 0:
                nxt = ""
                for d in deps[cur]:
                    if d in left and nxt == "":
                        nxt = d
                path.append(nxt)
                if nxt in pos:
                    chain = path[pos[nxt]:]
                else:
                    pos[nxt] = len(path) - 1
                    cur = nxt
            if filemode:
                print("ОШИБКА: обнаружена циклическая зависимость!")
                print("Цепочка: " + " → ".join(chain))
                print("Невозможно определить порядок выполнения.")
                sys.exit(1)
            out = "ОШИБКА: циклическая зависимость: " + " → ".join(chain)
        elif cmd == "order":
            if len(ordlist) == 0:
                out = "Порядок: нет задач"
            else:
                out = "Порядок: " + ", ".join(ordlist)
        elif cmd == "stages":
            if len(stagelines) == 0:
                out = "нет задач"
            else:
                out = "\n".join(stagelines)
        else:
            ready = []
            for t in sorted(deps):
                if status[t] == WAIT:
                    allok = True
                    for d in deps[t]:
                        if status[d] != DONE:
                            allok = False
                    if allok:
                        ready.append(t)
            res = ["Проверка зависимостей: циклов не обнаружено.", "",
                   "Задачи, готовые к выполнению прямо сейчас:"]
            if len(ready) == 0:
                res.append("  нет")
            for t in ready:
                if titles[t] == "":
                    res.append("  ✓ " + t)
                else:
                    res.append("  ✓ " + t + ': "' + titles[t] + '"')
            res.append("")
            res.append("Порядок выполнения всех задач (топологическая сортировка):")
            if len(ordlist) == 0:
                res.append("  нет задач")
            num = 0
            for t in ordlist:
                num += 1
                if titles[t] == "":
                    res.append("  " + str(num) + ". " + t)
                else:
                    res.append("  " + str(num) + ". " + t + ': "' + titles[t] + '"')
            res.append("")
            res.append("Параллельные потоки (что можно делать одновременно):")
            if len(stagelines) == 0:
                res.append("  нет задач")
            for sl in stagelines:
                res.append("  " + sl)
            out = "\n".join(res)

    elif cmd == "add":
        if len(parts) < 2:
            out = "ОШИБКА: не указано имя задачи (add ИМЯ [ЗАВ1 ЗАВ2 ...])"
        elif parts[1] in deps:
            out = "ОШИБКА: задача " + parts[1] + " уже существует"
        else:
            newdeps = []
            for d in parts[2:]:
                if d not in newdeps:
                    newdeps.append(d)
            missing = ""
            for d in newdeps:
                if d not in deps and d != parts[1] and missing == "":
                    missing = d
            if parts[1] in newdeps:
                out = "ОШИБКА: циклическая зависимость: " + parts[1] + " → " + parts[1]
            elif missing != "":
                out = "ОШИБКА: зависимость от несуществующей задачи " + missing
            else:
                deps[parts[1]] = newdeps
                titles[parts[1]] = ""
                status[parts[1]] = WAIT
                deadline[parts[1]] = ""
                out = "Задача " + parts[1] + " добавлена"
                mutated = True

    elif cmd == "dep":
        if len(parts) != 3:
            out = "ОШИБКА: используйте: dep ИМЯ ОТ_ЧЕГО"
        elif parts[1] not in deps:
            out = "ОШИБКА: нет задачи " + parts[1]
        elif parts[2] not in deps:
            out = "ОШИБКА: нет задачи " + parts[2]
        elif parts[2] in deps[parts[1]]:
            out = parts[1] + " зависит от " + parts[2]
        elif parts[1] == parts[2]:
            out = "ОШИБКА: циклическая зависимость: " + parts[1] + " → " + parts[1]
        else:
            a = parts[1]
            b = parts[2]
            parent = {b: ""}
            queue = [b]
            qi = 0
            found = False
            while qi < len(queue) and not found:
                cur = queue[qi]
                qi += 1
                for d in deps[cur]:
                    if d not in parent:
                        parent[d] = cur
                        if d == a:
                            found = True
                        queue.append(d)
            if found:
                path = [a]
                cur = a
                while cur != b:
                    cur = parent[cur]
                    path.append(cur)
                path.reverse()
                out = "ОШИБКА: циклическая зависимость: " + a + " → " + " → ".join(path)
            else:
                deps[a].append(b)
                out = a + " зависит от " + b
                mutated = True

    elif cmd == "undep":
        if len(parts) != 3:
            out = "ОШИБКА: используйте: undep ИМЯ ОТ_ЧЕГО"
        elif parts[1] not in deps:
            out = "ОШИБКА: нет задачи " + parts[1]
        elif parts[2] not in deps[parts[1]]:
            out = "ОШИБКА: " + parts[1] + " не зависит от " + parts[2]
        else:
            deps[parts[1]].remove(parts[2])
            out = parts[1] + " больше не зависит от " + parts[2]
            mutated = True

    elif cmd == "remove":
        if len(parts) < 2 or len(parts) > 3 or (len(parts) == 3 and parts[2] != "--force"):
            out = "ОШИБКА: используйте: remove ИМЯ [--force]"
        elif parts[1] not in deps:
            out = "ОШИБКА: нет задачи " + parts[1]
        else:
            name = parts[1]
            who = []
            for t in deps:
                if name in deps[t]:
                    who.append(t)
            who.sort()
            if len(who) > 0 and len(parts) == 2:
                out = "ОШИБКА: нельзя удалить задачу " + name + ", от неё зависят: " + ", ".join(who)
            else:
                for t in who:
                    deps[t].remove(name)
                del deps[name]
                del titles[name]
                del status[name]
                del deadline[name]
                out = "Задача " + name + " удалена"
                mutated = True

    elif cmd == "done" or cmd == "fail" or cmd == "reset" or cmd == "status":
        if len(parts) != 2:
            out = "ОШИБКА: используйте: " + cmd + " ИМЯ"
        elif parts[1] not in deps:
            out = "ОШИБКА: нет задачи " + parts[1]
        else:
            name = parts[1]
            if status[name] == WAIT and name in blocked:
                state = "заблокирована"
            else:
                state = status[name]
            if cmd == "status":
                out = name + ": " + state
            elif cmd == "done":
                notdone = []
                for d in deps[name]:
                    if status[d] != DONE:
                        notdone.append(d)
                if state != WAIT:
                    out = "ОШИБКА: задача " + name + " не ожидает (" + state + ")"
                elif len(notdone) > 0:
                    out = "ОШИБКА: задача " + name + " ждёт выполнения зависимостей: " + ", ".join(sorted(notdone))
                else:
                    status[name] = DONE
                    out = "Задача " + name + " выполнена"
                    mutated = True
            elif cmd == "fail":
                if state != WAIT:
                    out = "ОШИБКА: задача " + name + " не ожидает (" + state + ")"
                else:
                    status[name] = FAIL
                    out = "Задача " + name + " провалена"
                    flag = "fail"
                    mutated = True
            else:
                if state != FAIL:
                    out = "ОШИБКА: задача " + name + " не провалена (" + state + ")"
                else:
                    status[name] = WAIT
                    out = "Задача " + name + " снова ожидает"
                    flag = "reset"
                    mutated = True

    elif cmd == "ready":
        ready = []
        for t in sorted(deps):
            if status[t] == WAIT:
                allok = True
                for d in deps[t]:
                    if status[d] != DONE:
                        allok = False
                if allok:
                    ready.append(t)
        if len(ready) == 0:
            out = "Готовы к выполнению: нет"
        else:
            out = "Готовы к выполнению: " + ", ".join(ready)

    elif cmd == "deadline" or cmd == "overdue":
        need = 3
        if cmd == "overdue":
            need = 2
        if len(parts) != need:
            out = "ОШИБКА: неверное число аргументов команды " + cmd
        else:
            ds = parts[need - 1]
            dok = len(ds) == 10 and ds[4] == "-" and ds[7] == "-"
            if dok:
                for p in (0, 1, 2, 3, 5, 6, 8, 9):
                    if ds[p] not in DIGITS:
                        dok = False
            if dok:
                dy = int(ds[0:4])
                dm = int(ds[5:7])
                dd = int(ds[8:10])
                dim = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
                if (dy % 4 == 0 and dy % 100 != 0) or dy % 400 == 0:
                    dim[1] = 29
                if dy < 1 or dm < 1 or dm > 12 or dd < 1 or dd > dim[dm - 1]:
                    dok = False
            if not dok:
                out = "ОШИБКА: неверная дата " + ds + " (нужен формат ГГГГ-ММ-ДД)"
            elif cmd == "deadline":
                if parts[1] not in deps:
                    out = "ОШИБКА: нет задачи " + parts[1]
                else:
                    deadline[parts[1]] = ds
                    out = "Задача " + parts[1] + ": дедлайн " + ds
            else:
                late = []
                for t in sorted(deps):
                    if deadline[t] != "" and deadline[t] < ds and status[t] != DONE:
                        late.append(t)
                if len(late) == 0:
                    out = "Просрочены: нет"
                else:
                    out = "Просрочены: " + ", ".join(late)

    elif cmd == "save":
        if len(parts) != 2:
            out = "ОШИБКА: используйте: save ФАЙЛ"
        else:
            data = {"tasks": {}}
            for t in deps:
                data["tasks"][t] = {"title": titles[t], "deps": deps[t], "status": status[t],
                                    "deadline": deadline[t]}
            try:
                fl = open(parts[1], "w", encoding="utf-8")
                json.dump(data, fl, ensure_ascii=False, indent=1)
                fl.close()
                out = "Сохранено в " + parts[1]
            except OSError:
                out = "ОШИБКА: не удалось записать файл " + parts[1]

    elif cmd == "load":
        if len(parts) != 2:
            out = "ОШИБКА: используйте: load ФАЙЛ"
        else:
            data = None
            loaded = False
            try:
                fl = open(parts[1], encoding="utf-8")
                data = json.load(fl)
                fl.close()
                loaded = True
            except (OSError, ValueError):
                out = "ОШИБКА: не удалось прочитать файл " + parts[1]
            if loaded:
                good = isinstance(data, dict) and isinstance(data.get("tasks"), dict)
                ndeps = {}
                ntitles = {}
                nstatus = {}
                ndead = {}
                if good:
                    for t in data["tasks"]:
                        e = data["tasks"][t]
                        if not isinstance(e, dict) or not isinstance(e.get("deps"), list):
                            good = False
                        elif not isinstance(e.get("title"), str) or e.get("status") not in (WAIT, DONE, FAIL):
                            good = False
                        elif not isinstance(e.get("deadline"), str):
                            good = False
                        else:
                            ndeps[t] = []
                            for d in e["deps"]:
                                if not isinstance(d, str):
                                    good = False
                                else:
                                    ndeps[t].append(d)
                            ntitles[t] = e["title"]
                            nstatus[t] = e["status"]
                            ndead[t] = e["deadline"]
                if good:
                    for t in ndeps:
                        for d in ndeps[t]:
                            if d not in ndeps:
                                good = False
                if not good:
                    out = "ОШИБКА: файл " + parts[1] + " повреждён или имеет неверный формат"
                else:
                    deps = ndeps
                    titles = ntitles
                    status = nstatus
                    deadline = ndead
                    out = "Загружено задач: " + str(len(deps))
                    mutated = True

    elif cmd == "badargs":
        out = "ОШИБКА: команда " + origcmd + " не принимает аргументов"

    else:
        out = "ОШИБКА: неизвестная команда " + cmd

    # какие задачи заблокированы после команды
    if mutated:
        blocked = set()
        failed = []
        for t in deps:
            if status[t] == FAIL:
                failed.append(t)
        if len(failed) > 0:
            rev = {}
            for t in deps:
                for d in deps[t]:
                    if d not in rev:
                        rev[d] = []
                    rev[d].append(t)
            seen = set(failed)
            stack = list(failed)
            while stack:
                cur = stack.pop()
                if cur in rev:
                    for u in rev[cur]:
                        if u not in seen:
                            seen.add(u)
                            stack.append(u)
                            if status[u] == WAIT:
                                blocked.add(u)
        if flag == "fail":
            newly = sorted(t for t in blocked if t not in before)
            if len(newly) > 0:
                out += "; заблокированы: " + ", ".join(newly)
        elif flag == "reset":
            freed = sorted(t for t in before if t not in blocked and t in deps)
            if len(freed) > 0:
                out += "; разблокированы: " + ", ".join(freed)
    print(out)
