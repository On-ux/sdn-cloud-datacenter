
from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    CONFIG_DISPATCHER,
    MAIN_DISPATCHER,
    DEAD_DISPATCHER,
    set_ev_cls
)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet
from ryu.lib.packet import ether_types
from ryu.topology import event
from ryu.topology.api import get_switch, get_link
from ryu.lib import hub

import networkx as nx


class DataCenterController(app_manager.RyuApp):

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(DataCenterController, self).__init__(*args, **kwargs)

        self.datapaths = {}
        self.mac_to_port = {}
        self.network = nx.Graph()
        self.allowed_ports = {}

        self.discovery_thread = hub.spawn(
            self.discover_topology
        )

    # =========================
    # SWITCH CONNECTION
    # =========================

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures,
                CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):

        datapath = ev.msg.datapath
        self.datapaths[datapath.id] = datapath

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        # Delete old flows
        match = parser.OFPMatch()

        mod = parser.OFPFlowMod(
            datapath=datapath,
            command=ofproto.OFPFC_DELETE,
            out_port=ofproto.OFPP_ANY,
            out_group=ofproto.OFPG_ANY,
            match=match
        )

        datapath.send_msg(mod)

        self.logger.info(
            "Switch connected: %s", datapath.id
        )

        self.install_table_miss(datapath)

    def install_table_miss(self, datapath):

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        actions = [
            parser.OFPActionOutput(
                ofproto.OFPP_CONTROLLER,
                ofproto.OFPCML_NO_BUFFER
            )
        ]

        match = parser.OFPMatch()

        self.add_flow(
            datapath,
            0,
            match,
            actions
        )

    # =========================
    # FLOW INSTALLATION
    # =========================

    def add_flow(self, datapath, priority, match, actions):

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        instructions = [
            parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS,
                actions
            )
        ]

        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=instructions
        )

        datapath.send_msg(mod)

    # =========================
    # TOPOLOGY DISCOVERY
    # =========================

    def discover_topology(self):

        while True:

            try:
                switches = get_switch(self, None)
                links = get_link(self, None)

                graph = nx.Graph()

                for switch in switches:
                    graph.add_node(switch.dp.id)

                for link in links:
                    src = link.src.dpid
                    dst = link.dst.dpid

                    graph.add_edge(
                        src,
                        dst,
                        src_port=link.src.port_no,
                        dst_port=link.dst.port_no
                    )

                self.network = graph

                # Build spanning tree
                if graph.number_of_nodes() > 0:
                    tree = nx.minimum_spanning_tree(graph)

                    allowed = {}

                    for src, dst, data in tree.edges(data=True):

                        allowed.setdefault(src, set()).add(
                            data['src_port']
                        )

                        allowed.setdefault(dst, set()).add(
                            data['dst_port']
                        )

                    self.allowed_ports = allowed

                    self.logger.info(
                        "Discovered switches: %s",
                        list(graph.nodes())
                    )

                    self.logger.info(
                        "Discovered links: %s",
                        list(graph.edges())
                    )

                    self.logger.info(
                        "Spanning tree links: %s",
                        list(tree.edges())
                    )

            except Exception as e:
                self.logger.error(
                    "Topology discovery error: %s", e
                )

            hub.sleep(10)

    # =========================
    # PACKET HANDLER
    # =========================

    @set_ev_cls(ofp_event.EventOFPPacketIn,
                MAIN_DISPATCHER)
    def packet_in_handler(self, ev):

        msg = ev.msg
        datapath = msg.datapath
        dpid = datapath.id

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        in_port = msg.match['in_port']

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)

        if eth is None:
            return

        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        dst = eth.dst
        src = eth.src

        self.mac_to_port.setdefault(dpid, {})

        self.mac_to_port[dpid][src] = in_port

        # Destination known
        if dst in self.mac_to_port[dpid]:

            out_port = self.mac_to_port[dpid][dst]

            actions = [
                parser.OFPActionOutput(out_port)
            ]

            match = parser.OFPMatch(
                in_port=in_port,
                eth_src=src,
                eth_dst=dst
            )

            self.add_flow(
                datapath,
                10,
                match,
                actions
            )

        else:

            # Flood only to allowed ports
            actions = []

            allowed = self.allowed_ports.get(
                dpid, set()
            )

            for port in allowed:
                if port != in_port:
                    actions.append(
                        parser.OFPActionOutput(port)
                    )

            # Do not flood back to the ingress port
            if not actions:
                actions = [
                    parser.OFPActionOutput(
                        ofproto.OFPP_FLOOD
                    )
                ]

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=ofproto.OFP_NO_BUFFER,
            in_port=in_port,
            actions=actions,
            data=msg.data
        )

        datapath.send_msg(out)

    # =========================
    # SWITCH EVENTS
    # =========================

    @set_ev_cls(event.EventSwitchEnter)
    def switch_enter_handler(self, ev):

        self.logger.info(
            "New switch detected: %s",
            ev.switch.dp.id
        )

    @set_ev_cls(event.EventLinkAdd)
    def link_add_handler(self, ev):

        self.logger.info(
            "New link detected: %s -> %s",
            ev.link.src.dpid,
            ev.link.dst.dpid
        )
import requests
import networkx as nx


RYU_API = "http://127.0.0.1:8080"


class TopologyDiscovery:

    def __init__(self):
        self.graph = nx.Graph()

    def discover_topology(self):

        self.graph.clear()

        # Récupérer les switches depuis Ryu
        switches_url = f"{RYU_API}/v1.0/topology/switches"
        switches_response = requests.get(switches_url, timeout=5)
        switches_response.raise_for_status()

        switches = switches_response.json()

        for switch in switches:
            dpid = switch["dpid"]
            self.graph.add_node(dpid)

        # Récupérer les liens depuis Ryu
        links_url = f"{RYU_API}/v1.0/topology/links"
        links_response = requests.get(links_url, timeout=5)
        links_response.raise_for_status()

        links = links_response.json()

        for link in links:
            source = link["src"]["dpid"]
            destination = link["dst"]["dpid"]

            self.graph.add_edge(
                source,
                destination,
                src_port=link["src"]["port_no"],
                dst_port=link["dst"]["port_no"]
            )

        return self.graph
