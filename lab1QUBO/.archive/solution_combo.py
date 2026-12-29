import sys
import json
import time
import math
import random
import os


def main():
    t0 = time.monotonic()
    budget = 9.0
    construct_budget = 0.2

    data = json.loads(sys.stdin.read())

    nodes = data["nodes"]
    services = data["services"]
    flows = data["flows"]

    same_rate = data["same_zone_rate"]
    cross_rate = data["cross_zone_rate"]

    seed = int(os.environ.get("QUBO_SEED", "0"))
    rnd = random.Random(seed)
    init_rnd = random.Random(seed + 1000)

    nidx = {n["id"]: i for i, n in enumerate(nodes)}
    sidx = {s["id"]: i for i, s in enumerate(services)}

    NN = len(nodes)
    NS = len(services)

    zone = [n["zone"] for n in nodes]
    cap_cpu = [n["cpu"] for n in nodes]
    cap_ram = [n["ram"] for n in nodes]
    act_cost = [n["activation_cost"] for n in nodes]

    s_cpu = [s["cpu"] for s in services]
    s_ram = [s["ram"] for s in services]
    s_group = [s["replica_group"] for s in services]

    allowed = [
        [nidx[x] for x in s["allowed_nodes"]]
        for s in services
    ]
    allowed_set = [set(a) for a in allowed]

    def rate(a, b):
        if a == b:
            return 0
        if zone[a] == zone[b]:
            return same_rate
        return cross_rate

    adj = [[] for _ in range(NS)]
    flow_list = []

    for f in flows:
        u = sidx[f["from"]]
        v = sidx[f["to"]]
        vol = f["volume"]

        flow_list.append((u, v, vol))
        adj[u].append((v, vol))
        adj[v].append((u, vol))

    pair_volume = {}
    for u, v, vol in flow_list:
        key = (u, v) if u < v else (v, u)
        pair_volume[key] = pair_volume.get(key, 0) + vol

    colocate_candidates = []
    for (u, v), vol in pair_volume.items():
        common = allowed_set[u] & allowed_set[v]
        if common:
            colocate_candidates.append((vol, u, v, tuple(common)))

    colocate_candidates.sort(key=lambda t: -t[0])
    TOP_K = min(60, len(colocate_candidates))
    colocate_candidates = colocate_candidates[:TOP_K]

    D1 = 2000.0
    D2 = 2000.0
    D3 = 200000.0

    place = [-1] * NS

    load_cpu = [0] * NN
    load_ram = [0] * NN
    used_count = [0] * NN

    gz_count = {}

    def pairs(k):
        return k * (k - 1) // 2

    def can_place(s, n):
        if load_cpu[n] + s_cpu[s] > cap_cpu[n]:
            return False

        if load_ram[n] + s_ram[s] > cap_ram[n]:
            return False

        g = s_group[s]

        if g is not None:
            if gz_count.get((g, zone[n]), 0) > 0:
                return False

        return True

    def add_cost(s, n):
        c = 0.0

        if used_count[n] == 0:
            c += act_cost[n]

        for other, vol in adj[s]:
            if place[other] != -1:
                c += vol * rate(n, place[other])

        nl_cpu = load_cpu[n] + s_cpu[s]
        c += D1 * max(0, nl_cpu - cap_cpu[n]) ** 2

        nl_ram = load_ram[n] + s_ram[s]
        c += D2 * max(0, nl_ram - cap_ram[n]) ** 2

        g = s_group[s]

        if g is not None:
            k = gz_count.get((g, zone[n]), 0)
            c += D3 * pairs(k + 1)

        return c

    def commit(s, n):
        used_count[n] += 1
        load_cpu[n] += s_cpu[s]
        load_ram[n] += s_ram[s]

        g = s_group[s]

        if g is not None:
            key = (g, zone[n])
            gz_count[key] = gz_count.get(key, 0) + 1

        place[s] = n

    def real_cost_of(placement):
        uc = [0] * NN
        for n in placement:
            uc[n] += 1
        c = sum(act_cost[n] for n in range(NN) if uc[n] > 0)
        for u, v, vol in flow_list:
            c += vol * rate(placement[u], placement[v])
        return c

    def emit_placement(placement):
        out = {
            services[s]["id"]: nodes[placement[s]]["id"]
            for s in range(NS)
        }
        print(json.dumps({"placement": out}), flush=True)

    best_place = None
    best_initial_cost = float("inf")

    attempt = 0
    while time.monotonic() - t0 < construct_budget:
        attempt += 1

        place[:] = [-1] * NS
        load_cpu[:] = [0] * NN
        load_ram[:] = [0] * NN
        used_count[:] = [0] * NN
        gz_count.clear()

        order = sorted(
            range(NS),
            key=lambda s: (
                len(allowed[s]),
                -s_cpu[s],
                -s_ram[s],
                init_rnd.random()
            )
        )

        success = True

        for s in order:
            candidates = []

            for n in allowed[s]:
                if not can_place(s, n):
                    continue

                c = add_cost(s, n)
                candidates.append((c, n))

            if not candidates:
                success = False
                break

            candidates.sort()

            top = candidates[:3]
            _, best_n = init_rnd.choice(top)

            commit(s, best_n)

        if not success:
            continue

        cost = real_cost_of(place)

        if cost < best_initial_cost:
            best_initial_cost = cost
            best_place = place.copy()
            emit_placement(best_place)

    if best_place is None:
        print(
            "Could not construct feasible placement",
            file=sys.stderr
        )
        return

    place[:] = [-1] * NS
    load_cpu[:] = [0] * NN
    load_ram[:] = [0] * NN
    used_count[:] = [0] * NN
    gz_count.clear()

    for s, n in enumerate(best_place):
        commit(s, n)

    print(
        f"Best initial cost: {best_initial_cost}, attempts={attempt}, "
        f"construct_time={time.monotonic()-t0:.3f}, "
        f"colocate_candidates={len(colocate_candidates)}",
        file=sys.stderr
    )

    def delta_move(s, n):
        o = place[s]

        if n == o:
            return 0.0

        d = 0.0

        if used_count[o] == 1:
            d -= act_cost[o]

        if used_count[n] == 0:
            d += act_cost[n]

        for other, vol in adj[s]:
            po = place[other]
            d += vol * (rate(n, po) - rate(o, po))

        nl_cpu_o = load_cpu[o] - s_cpu[s]
        d += D1 * (
            max(0, nl_cpu_o - cap_cpu[o]) ** 2
            - max(0, load_cpu[o] - cap_cpu[o]) ** 2
        )

        nl_cpu_n = load_cpu[n] + s_cpu[s]
        d += D1 * (
            max(0, nl_cpu_n - cap_cpu[n]) ** 2
            - max(0, load_cpu[n] - cap_cpu[n]) ** 2
        )

        nl_ram_o = load_ram[o] - s_ram[s]
        d += D2 * (
            max(0, nl_ram_o - cap_ram[o]) ** 2
            - max(0, load_ram[o] - cap_ram[o]) ** 2
        )

        nl_ram_n = load_ram[n] + s_ram[s]
        d += D2 * (
            max(0, nl_ram_n - cap_ram[n]) ** 2
            - max(0, load_ram[n] - cap_ram[n]) ** 2
        )

        g = s_group[s]

        if g is not None:
            zo = zone[o]
            zn = zone[n]

            if zo != zn:
                ko = gz_count.get((g, zo), 0)
                kn = gz_count.get((g, zn), 0)

                d += D3 * (pairs(ko - 1) - pairs(ko))
                d += D3 * (pairs(kn + 1) - pairs(kn))

        return d

    def apply_move(s, n):
        o = place[s]

        used_count[o] -= 1
        used_count[n] += 1

        load_cpu[o] -= s_cpu[s]
        load_cpu[n] += s_cpu[s]

        load_ram[o] -= s_ram[s]
        load_ram[n] += s_ram[s]

        g = s_group[s]

        if g is not None:
            zo = zone[o]
            zn = zone[n]

            gz_count[(g, zo)] = gz_count.get((g, zo), 0) - 1
            gz_count[(g, zn)] = gz_count.get((g, zn), 0) + 1

        place[s] = n

    def feasible():
        for n in range(NN):
            if load_cpu[n] > cap_cpu[n]:
                return False

            if load_ram[n] > cap_ram[n]:
                return False

        for count in gz_count.values():
            if count > 1:
                return False

        return True

    def real_cost():
        c = sum(
            act_cost[n]
            for n in range(NN)
            if used_count[n] > 0
        )

        for u, v, vol in flow_list:
            c += vol * rate(place[u], place[v])

        return c

    def emit():
        placement = {
            services[s]["id"]: nodes[place[s]]["id"]
            for s in range(NS)
        }

        print(
            json.dumps({"placement": placement}),
            flush=True
        )

    best_cost = best_initial_cost

    T0 = 40.0
    Tend = 0.05

    active_list = list(range(NS))
    active_pos = list(range(NS))
    in_active = [True] * NS
    fail_count = [0] * NS
    FAIL_THRESHOLD = 8

    def deactivate(s):
        if not in_active[s]:
            return
        pos = active_pos[s]
        last_s = active_list[-1]
        active_list[pos] = last_s
        active_pos[last_s] = pos
        active_list.pop()
        in_active[s] = False

    def activate(s):
        fail_count[s] = 0
        if in_active[s]:
            return
        active_pos[s] = len(active_list)
        active_list.append(s)
        in_active[s] = True

    def touch(s):
        activate(s)
        for other, _vol in adj[s]:
            activate(other)

    def note_fail(s):
        fail_count[s] += 1
        if fail_count[s] >= FAIL_THRESHOLD:
            deactivate(s)

    def pick_service():
        if active_list and rnd.random() < 0.9:
            idx = rnd.randrange(len(active_list))
            return active_list[idx]
        return rnd.randrange(NS)

    while True:
        elapsed = time.monotonic() - t0

        if elapsed > budget:
            break

        rest = max(budget - construct_budget, 1e-6)
        frac = (elapsed - construct_budget) / rest
        frac = min(max(frac, 0.0), 1.0)
        T = T0 * ((Tend / T0) ** frac)

        move_kind = rnd.random()

        if move_kind < 0.15 and colocate_candidates:
            _vol, u, v, common = colocate_candidates[
                rnd.randrange(len(colocate_candidates))
            ]
            target = common[rnd.randrange(len(common))]

            ou, ov = place[u], place[v]

            if ou == target and ov == target:
                continue

            d_total = 0.0
            moved_u = False
            moved_v = False

            if ou != target:
                d_total += delta_move(u, target)
                apply_move(u, target)
                moved_u = True

            if ov != target:
                d_total += delta_move(v, target)
                apply_move(v, target)
                moved_v = True

            if d_total <= 0 or rnd.random() < math.exp(-d_total / max(T, 1e-6)):
                touch(u)
                touch(v)
            else:
                if moved_v:
                    apply_move(v, ov)
                if moved_u:
                    apply_move(u, ou)
                note_fail(u)
                note_fail(v)
                continue

        elif move_kind < 0.45:
            s1 = pick_service()
            n1 = place[s1]

            s2 = None
            for _try in range(5):
                cand = rnd.randrange(NS)
                if cand == s1:
                    continue
                n2 = place[cand]
                if n2 == n1:
                    continue
                if n2 in allowed_set[s1] and n1 in allowed_set[cand]:
                    s2 = cand
                    break

            if s2 is None:
                note_fail(s1)
                continue

            n2 = place[s2]

            d1 = delta_move(s1, n2)
            apply_move(s1, n2)
            d2 = delta_move(s2, n1)
            total = d1 + d2

            if total <= 0 or rnd.random() < math.exp(-total / max(T, 1e-6)):
                apply_move(s2, n1)
                touch(s1)
                touch(s2)
            else:
                apply_move(s1, n1)
                note_fail(s1)
                continue
        else:
            s = pick_service()
            cand = allowed[s]

            if len(cand) < 2:
                note_fail(s)
                continue

            n = cand[rnd.randrange(len(cand))]

            if n == place[s]:
                continue

            d = delta_move(s, n)

            if d <= 0 or rnd.random() < math.exp(-d / max(T, 1e-6)):
                apply_move(s, n)
                touch(s)
            else:
                note_fail(s)
                continue

        if feasible():
            c = real_cost()

            if best_cost is None or c < best_cost:
                best_cost = c
                emit()


if __name__ == "__main__":
    main()
