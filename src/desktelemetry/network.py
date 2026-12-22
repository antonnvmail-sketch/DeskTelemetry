from time import monotonic

import psutil


def selected_interfaces(config: dict) -> tuple[str, ...] | None:
    index, network = next(
        (index, module)
        for index, module in enumerate(config["modules"])
        if module["id"] == "network"
    )
    value = network.get("interfaces", "auto")
    if value == "auto":
        return None
    if isinstance(value, list) and value and all(
        isinstance(name, str) and name and not any(char.isspace() for char in name)
        for name in value
    ) and len(set(value)) == len(value):
        return tuple(value)
    raise ValueError(f"modules[{index}].interfaces: укажите auto или список уникальных имён")


class NetworkSampler:
    def __init__(self, interfaces: tuple[str, ...] | None, *, watch: bool):
        self.interfaces = interfaces
        self.watch = watch
        self.previous: dict[str, tuple[int, int]] = {}
        self.previous_at = 0.0

    def __call__(self) -> dict:
        try:
            counters = psutil.net_io_counters(pernic=True, nowrap=False)
        except (OSError, psutil.Error):
            self.previous = {}
            raise
        if not counters or (
            self.interfaces is not None and any(name not in counters for name in self.interfaces)
        ):
            self.previous = {}
            return {}

        names = self.interfaces if self.interfaces is not None else sorted(counters)
        current = {name: (counters[name].bytes_recv, counters[name].bytes_sent) for name in names}
        received = sum(pair[0] for pair in current.values())
        sent = sum(pair[1] for pair in current.values())
        metrics = {"received_bytes": received, "sent_bytes": sent, "interfaces": list(names)}
        if not self.watch:
            return metrics

        now = monotonic()
        elapsed = now - self.previous_at
        comparable = current.keys() == self.previous.keys() and elapsed > 0 and all(
            rx >= self.previous[name][0] and tx >= self.previous[name][1]
            for name, (rx, tx) in current.items()
        )
        metrics["download_bytes_per_second"] = None
        metrics["upload_bytes_per_second"] = None
        if comparable:
            metrics["download_bytes_per_second"] = (
                received - sum(pair[0] for pair in self.previous.values())
            ) / elapsed
            metrics["upload_bytes_per_second"] = (
                sent - sum(pair[1] for pair in self.previous.values())
            ) / elapsed
        self.previous = current
        self.previous_at = now
        return metrics
