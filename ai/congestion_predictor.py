import time
import json
import urllib.request
from collections import defaultdict, deque
from statistics import linear_regression
from prometheus_client import start_http_server, Gauge

PROMETHEUS = "http://localhost:9090"
INTERVAL = 5
HISTORY_SIZE = 12
PREDICTION_SECONDS = 30
THRESHOLD_MBPS = 80

history = defaultdict(lambda: deque(maxlen=HISTORY_SIZE))
previous = {}

current_metric = Gauge(
    "ai_current_traffic_mbps",
    "Current traffic in Mbps",
    ["switch", "port"]
)

predicted_metric = Gauge(
    "ai_predicted_traffic_mbps",
    "Predicted traffic in Mbps after 30 seconds",
    ["switch", "port"]
)

congestion_metric = Gauge(
    "ai_congestion_status",
    "Predicted congestion: 1=yes, 0=no",
    ["switch", "port"]
)


def get_metrics():
    url = PROMETHEUS + "/api/v1/query?query=sdn_port_rx_bytes"

    with urllib.request.urlopen(url, timeout=5) as response:
        data = json.loads(response.read())

    return data["data"]["result"]


def predict():
    now = time.time()

    for item in get_metrics():
        metric = item["metric"]
        switch = metric.get("switch")
        port = metric.get("port")
        key = (switch, port)

        current_bytes = float(item["value"][1])

        if key in previous:
            old_bytes, old_time = previous[key]
            elapsed = now - old_time

            if elapsed > 0:
                rate = max(
                    0,
                    (current_bytes - old_bytes) * 8 / elapsed / 1_000_000
                )
                history[key].append((now, rate))

        previous[key] = (current_bytes, now)

        samples = history[key]

        if len(samples) < 5:
            continue

        times = [t - samples[0][0] for t, _ in samples]
        rates = [r for _, r in samples]

        slope, intercept = linear_regression(times, rates)

        current_rate = rates[-1]

        future_rate = max(
            0,
            slope * (times[-1] + PREDICTION_SECONDS) + intercept
        )

        status = 1 if future_rate >= THRESHOLD_MBPS else 0

        labels = {"switch": switch, "port": port}

        current_metric.labels(**labels).set(current_rate)
        predicted_metric.labels(**labels).set(future_rate)
        congestion_metric.labels(**labels).set(status)

        print(
            f"Switch {switch} | Port {port} | "
            f"Current: {current_rate:.2f} Mbps | "
            f"Predicted: {future_rate:.2f} Mbps | "
            f"{'CONGESTION PREDICTED' if status else 'NORMAL'}"
        )


if __name__ == "__main__":
    start_http_server(9102)
    print("AI Prometheus Exporter running on port 9102")

    while True:
        try:
            predict()
        except Exception as error:
            print("Prediction error:", error)

        time.sleep(INTERVAL)
