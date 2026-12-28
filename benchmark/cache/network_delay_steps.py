# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


@contextmanager
def delay_client_packets(milliseconds: int) -> Generator[None]:
    client.succeed(f"tc qdisc add dev eth1 root netem delay {milliseconds}ms limit 1000000")
    ping = client.succeed("ping -q -c 20 -i 0.05 server")
    shortest_ms = float(ping.split(" = ")[1].split("/")[0])
    assert milliseconds <= shortest_ms < milliseconds + 2, f"The network delay is {shortest_ms} ms instead of {milliseconds} ms."
    yield
    dropped_packets = json.loads(client.succeed("tc -statistics -json qdisc show dev eth1 root"))[0]["drops"]
    assert dropped_packets == 0, f"The simulated network lost {dropped_packets} packets."
    client.succeed("tc qdisc delete dev eth1 root")


def count_round_trips(command_ms_by_delay: dict[int, float]) -> float:
    (short_delay, short_ms), (long_delay, long_ms) = sorted(command_ms_by_delay.items())
    return (long_ms - short_ms) / (long_delay - short_delay)
