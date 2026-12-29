import sys
import json
import time
import math
import random
import os


def main():
    t0 = time.monotonic()
    budget = 9.0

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

    best_place = None
    best_initial_cost = float("inf")

    for attempt in range(100):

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

        cost = sum(
            act_cost[n]
            for n in range(NN)
            if used_count[n] > 0
        )

        for u, v, vol in flow_list:
            cost += vol * rate(place[u], place[v])

        if cost < best_initial_cost:
            best_initial_cost = cost
            best_place = place.copy()

    if best_place is None:
        print(
            "could not construct feasible placement",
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
        f"best initial cost: {best_initial_cost}",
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

    best_cost = None

    if feasible():
        best_cost = real_cost()
        emit()

        def can_move(s, n):
            old = place[s]

            if n == old:
                return False

            if load_cpu[n] + s_cpu[s] > cap_cpu[n]:
                return False

            if load_ram[n] + s_ram[s] > cap_ram[n]:
                return False

            g = s_group[s]

            if g is not None and zone[n] != zone[old]:
                if gz_count.get((g, zone[n]), 0) > 0:
                    return False

            return True

        best_cost = real_cost()
        emit()

        greedy_duration = 1.0
        greedy_deadline = t0 + greedy_duration


        while time.monotonic() < greedy_deadline:

            s = rnd.randrange(NS)
            n = rnd.choice(allowed[s])

            if not can_move(s, n):
                continue

            d = delta_move(s, n)

            if d < 0:
                apply_move(s, n)

                c = real_cost()

                if c < best_cost:
                    best_cost = c
                    emit()

        print(
            f"ffter greedy: {best_cost}",
            file=sys.stderr
        )


        T0 = 40.0
        Tend = 0.05

        anneal_start = time.monotonic()
        anneal_end = t0 + budget
        anneal_duration = max(0.001, anneal_end - anneal_start)

        while True:

            now = time.monotonic()

            if now >= anneal_end:
                break

            frac = (now - anneal_start) / anneal_duration
            T = T0 * ((Tend / T0) ** frac)

            do_swap = rnd.random() < 0.3

            if do_swap:

                s1 = rnd.randrange(NS)
                n1 = place[s1]

                s2 = None

                for _try in range(5):
                    candidate = rnd.randrange(NS)

                    if candidate == s1:
                        continue

                    n2_candidate = place[candidate]

                    if n2_candidate == n1:
                        continue

                    if (
                            n2_candidate in allowed_set[s1]
                            and n1 in allowed_set[candidate]
                    ):
                        s2 = candidate
                        break

                if s2 is None:
                    continue

                n2 = place[s2]

                d1 = delta_move(s1, n2)
                apply_move(s1, n2)

                d2 = delta_move(s2, n1)
                total = d1 + d2

                apply_move(s2, n1)

                if not feasible():
                    apply_move(s2, n2)
                    apply_move(s1, n1)
                    continue

                accept = (
                        total <= 0
                        or rnd.random() < math.exp(-total / max(T, 1e-6))
                )

                if not accept:
                    apply_move(s2, n2)
                    apply_move(s1, n1)
                    continue

            else:

                s = rnd.randrange(NS)
                n = rnd.choice(allowed[s])

                if not can_move(s, n):
                    continue

                d = delta_move(s, n)

                accept = (
                        d <= 0
                        or rnd.random() < math.exp(-d / max(T, 1e-6))
                )

                if not accept:
                    continue

                apply_move(s, n)

            c = real_cost()

            if c < best_cost:
                best_cost = c
                emit()

        print(
            f"final best cost: {best_cost}",
            file=sys.stderr
        )

if __name__ == "__main__":
    main()
