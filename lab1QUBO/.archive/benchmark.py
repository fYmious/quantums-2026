import json
import os
import selectors
import subprocess
import sys
import time


def calculate_cost(data, placement):
    nodes = data["nodes"]

    node_by_id = {
        node["id"]: node
        for node in nodes
    }

    used_nodes = set(placement.values())

    cost = sum(
        node_by_id[node_id]["activation_cost"]
        for node_id in used_nodes
    )

    for flow in data["flows"]:
        node_a = node_by_id[placement[flow["from"]]]
        node_b = node_by_id[placement[flow["to"]]]

        if node_a["id"] == node_b["id"]:
            rate = 0
        elif node_a["zone"] == node_b["zone"]:
            rate = data["same_zone_rate"]
        else:
            rate = data["cross_zone_rate"]

        cost += flow["volume"] * rate

    return cost


def main():
    if len(sys.argv) != 3:
        print(
            "Usage: python benchmark.py <input.json> <solver.py>"
        )
        sys.exit(1)

    input_path = sys.argv[1]
    solver_path = os.path.abspath(sys.argv[2])

    with open(input_path) as f:
        data = json.load(f)

    checkpoints = [1.0, 3.0, 10.0]
    snapshots = {}

    best_cost = None
    start = time.monotonic()

    process = subprocess.Popen(
        [sys.executable, solver_path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    process.stdin.write(json.dumps(data))
    process.stdin.close()

    selector = selectors.DefaultSelector()
    selector.register(
        process.stdout,
        selectors.EVENT_READ
    )

    stdout_open = True
    checkpoint_index = 0

    while checkpoint_index < len(checkpoints):

        now = time.monotonic()
        elapsed = now - start

        if checkpoint_index >= len(checkpoints):
            break

        next_checkpoint = checkpoints[checkpoint_index]
        timeout = max(0, next_checkpoint - elapsed)

        if stdout_open:
            events = selector.select(timeout)

            for key, _ in events:
                line = key.fileobj.readline()

                if not line:
                    selector.unregister(key.fileobj)
                    stdout_open = False
                    continue

                try:
                    result = json.loads(line)
                    placement = result["placement"]

                    cost = calculate_cost(data, placement)

                    if best_cost is None or cost < best_cost:
                        best_cost = cost

                    print(
                        f"Candidate at {time.monotonic() - start:.3f}s: "
                        f"cost={cost}",
                        file=sys.stderr
                    )

                except (json.JSONDecodeError, KeyError) as error:
                    print(
                        f"Invalid solver output: {error}",
                        file=sys.stderr
                    )

        else:
            time.sleep(timeout)

        elapsed = time.monotonic() - start

        while (
            checkpoint_index < len(checkpoints)
            and elapsed >= checkpoints[checkpoint_index]
        ):
            checkpoint = checkpoints[checkpoint_index]
            snapshots[checkpoint] = best_cost
            checkpoint_index += 1

    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()

    selector.close()

    print()
    print(f"Solver exit code: {process.returncode}")
    print(f"Results for {input_path}:")

    for checkpoint in checkpoints:
        print(
            f"  Q at {checkpoint:>4.0f}s: "
            f"{snapshots.get(checkpoint)}"
        )


if __name__ == "__main__":
    main()
