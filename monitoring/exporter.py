import requests
import time

from prometheus_client import start_http_server, Gauge

RYU_API = "http://127.0.0.1:8080"

# Métriques des ports
rx_packets = Gauge(
    "sdn_port_rx_packets",
    "Number of packets received",
    ["switch", "port"]
)

tx_packets = Gauge(
    "sdn_port_tx_packets",
    "Number of packets transmitted",
    ["switch", "port"]
)

rx_bytes = Gauge(
    "sdn_port_rx_bytes",
    "Number of bytes received",
    ["switch", "port"]
)

tx_bytes = Gauge(
    "sdn_port_tx_bytes",
    "Number of bytes transmitted",
    ["switch", "port"]
)

rx_dropped = Gauge(
    "sdn_port_rx_dropped",
    "Number of received packets dropped",
    ["switch", "port"]
)

tx_dropped = Gauge(
    "sdn_port_tx_dropped",
    "Number of transmitted packets dropped",
    ["switch", "port"]
)


def collect_metrics():

    try:
        response = requests.get(
            f"{RYU_API}/stats/switches",
            timeout=3
        )
        response.raise_for_status()

        switches = response.json()

        for switch in switches:

            response = requests.get(
                f"{RYU_API}/stats/port/{switch}",
                timeout=3
            )
            response.raise_for_status()

            ports_data = response.json()

            for port in ports_data.get(str(switch), []):

                port_no = str(port["port_no"])

                if port_no == "LOCAL":
                    continue

                labels = {
                    "switch": str(switch),
                    "port": port_no
                }

                rx_packets.labels(**labels).set(port["rx_packets"])
                tx_packets.labels(**labels).set(port["tx_packets"])

                rx_bytes.labels(**labels).set(port["rx_bytes"])
                tx_bytes.labels(**labels).set(port["tx_bytes"])

                rx_dropped.labels(**labels).set(port["rx_dropped"])
                tx_dropped.labels(**labels).set(port["tx_dropped"])

        print("Metrics updated successfully")

    except requests.RequestException as error:
        print(f"Ryu API error: {error}")


if __name__ == "__main__":

    start_http_server(9101)

    print("SDN Prometheus Exporter started on port 9101")

    while True:
        collect_metrics()
        time.sleep(5)
