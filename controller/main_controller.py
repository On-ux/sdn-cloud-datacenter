import networkx as nx
import zlib

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    CONFIG_DISPATCHER,
    MAIN_DISPATCHER,
    set_ev_cls
)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types, tcp, tcp
from ryu.topology.api import get_switch, get_link
from ryu.lib import hub

from path_computation import PathComputation


class DataCenterController(app_manager.RyuApp):

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    FORWARDING_COOKIE = 0x10

    def __init__(self, *args, **kwargs):

        super(DataCenterController, self).__init__(
            *args, **kwargs
        )

        self.datapaths = {}
        self.hosts = {}

        self.network = PathComputation()

        self.link_to_port = {}
        self.switch_ports = {}
        self.host_ports = {}
        self.allowed_ports = {}

        self.previous_links = None

        # Track installed ECMP groups
        self.installed_groups = {}

        self.discovery_thread = hub.spawn(
            self.discover_topology
        )

    # ==========================================
    # 1. INSTALL OPENFLOW FLOW
    # ==========================================

    def add_flow(self, datapath, priority, match, actions):

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        instructions = [
            parser.OFPInstructionActions(
                ofproto.OFPIT_APPLY_ACTIONS,
                actions
            )
        ]

        cookie = (
            self.FORWARDING_COOKIE
            if priority == 10
            else 0
        )

        mod = parser.OFPFlowMod(
            datapath=datapath,
            cookie=cookie,
            priority=priority,
            match=match,
            instructions=instructions,
            idle_timeout=0
        )

        datapath.send_msg(mod)

    # ==========================================
    # 2. DELETE OLD FORWARDING FLOWS
    # ==========================================

    def delete_forwarding_flows(self):

        for datapath in self.datapaths.values():

            parser = datapath.ofproto_parser
            ofproto = datapath.ofproto

            mod = parser.OFPFlowMod(
                datapath=datapath,
                cookie=self.FORWARDING_COOKIE,
                cookie_mask=0xffffffffffffffff,
                table_id=ofproto.OFPTT_ALL,
                command=ofproto.OFPFC_DELETE,
                out_port=ofproto.OFPP_ANY,
                out_group=ofproto.OFPG_ANY,
                match=parser.OFPMatch()
            )

            datapath.send_msg(mod)

        self.logger.info(
            "Old forwarding flows deleted"
        )

    # ==========================================
    # 3. DELETE OLD ECMP GROUPS
    # ==========================================

    def delete_ecmp_groups(self):

        for datapath in self.datapaths.values():

            parser = datapath.ofproto_parser
            ofproto = datapath.ofproto

            group_mod = parser.OFPGroupMod(
                datapath=datapath,
                command=ofproto.OFPGC_DELETE,
                type_=ofproto.OFPGT_SELECT,
                group_id=ofproto.OFPG_ALL,
                buckets=[]
            )

            datapath.send_msg(group_mod)

        self.installed_groups.clear()

        self.logger.info(
            "Old ECMP groups deleted"
        )

    # ==========================================
    # 4. INSTALL ECMP SELECT GROUP
    # ==========================================

    def install_select_group(
        self, datapath, src, dst, output_ports, queue_id=0
    ):

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        # Generate a deterministic group ID
        group_id = zlib.crc32(
            f"{datapath.id}-{src}-{dst}".encode()
        ) & 0x7fffffff

        if group_id == 0:
            group_id = 1

        buckets = []

        for port in sorted(output_ports):

            actions = [
                parser.OFPActionSetQueue(queue_id),
                parser.OFPActionOutput(port)
            ]

            bucket = parser.OFPBucket(
                weight=1,
                watch_port=ofproto.OFPP_ANY,
                watch_group=ofproto.OFPG_ANY,
                actions=actions
            )

            buckets.append(bucket)

        key = (datapath.id, group_id)

        # Add a new group or modify an existing group
        command = (
            ofproto.OFPGC_MODIFY
            if key in self.installed_groups
            else ofproto.OFPGC_ADD
        )

        group_mod = parser.OFPGroupMod(
            datapath=datapath,
            command=command,
            type_=ofproto.OFPGT_SELECT,
            group_id=group_id,
            buckets=buckets
        )

        datapath.send_msg(group_mod)

        self.installed_groups[key] = True

        self.logger.info(
            "ECMP SELECT group installed: "
            "switch=%s group=%s ports=%s",
            datapath.id,
            group_id,
            sorted(output_ports)
        )

        return group_id

    # ==========================================
    # 5. SWITCH CONNECTION
    # ==========================================

    @set_ev_cls(
        ofp_event.EventOFPSwitchFeatures,
        CONFIG_DISPATCHER
    )

    def switch_features_handler(self, ev):

        datapath = ev.msg.datapath

        self.datapaths[datapath.id] = datapath

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        actions = [
            parser.OFPActionOutput(
                ofproto.OFPP_CONTROLLER,
                ofproto.OFPCML_NO_BUFFER
            )
        ]

        # Default rule
        self.add_flow(
            datapath,
            0,
            parser.OFPMatch(),
            actions
        )

        self.logger.info(
            "Switch connected: %s",
            datapath.id
        )

    # ==========================================
    # 6. TOPOLOGY DISCOVERY
    # ==========================================

    def discover_topology(self):

        while True:

            try:

                switches = get_switch(self, None)
                links = get_link(self, None)

                switch_ids = [
                    switch.dp.id
                    for switch in switches
                ]

                new_links = set()
                link_pairs = []

                self.link_to_port = {}
                self.switch_ports = {}
                self.host_ports = {}

                for dpid in switch_ids:

                    self.switch_ports[dpid] = set()

                # Discover physical links
                for link in links:

                    src = link.src.dpid
                    dst = link.dst.dpid

                    src_port = link.src.port_no
                    dst_port = link.dst.port_no

                    if src not in self.switch_ports:
                        continue

                    if dst not in self.switch_ports:
                        continue

                    new_links.add(
                        tuple(sorted((src, dst)))
                    )

                    self.link_to_port[(src, dst)] = (
                        src_port,
                        dst_port
                    )

                    self.link_to_port[(dst, src)] = (
                        dst_port,
                        src_port
                    )

                    self.switch_ports[src].add(
                        src_port
                    )

                    self.switch_ports[dst].add(
                        dst_port
                    )

                    link_pairs.append((src, dst))

                # Detect topology changes
                if (
                    self.previous_links is not None
                    and new_links != self.previous_links
                ):

                    self.logger.warning(
                        "TOPOLOGY CHANGE DETECTED"
                    )

                    # Delete old forwarding rules
                    self.delete_forwarding_flows()

                    # Delete old ECMP groups
                    self.delete_ecmp_groups()

                self.previous_links = new_links.copy()

                # Update NetworkX graph
                self.network.update_topology(
                    switch_ids,
                    link_pairs
                )

                # Identify host-facing ports
                for switch in switches:

                    dpid = switch.dp.id

                    for port in switch.ports:

                        port_no = port.port_no

                        if (
                            port_no not in self.switch_ports[dpid]
                            and port_no != ofproto_v1_3.OFPP_LOCAL
                        ):

                            self.host_ports.setdefault(
                                dpid, set()
                            ).add(port_no)

                # Build MST for controlled flooding
                graph = self.network.graph

                tree = nx.minimum_spanning_tree(graph)

                self.allowed_ports = {}

                for src, dst in tree.edges():

                    ports = self.link_to_port.get(
                        (src, dst)
                    )

                    if ports is None:
                        continue

                    src_port, dst_port = ports

                    self.allowed_ports.setdefault(
                        src, set()
                    ).add(src_port)

                    self.allowed_ports.setdefault(
                        dst, set()
                    ).add(dst_port)

                self.logger.info(
                    "Discovered switches: %s",
                    switch_ids
                )

                self.logger.info(
                    "Physical links: %s",
                    sorted(new_links)
                )

                self.logger.info(
                    "Flooding tree links: %s",
                    list(tree.edges())
                )

            except Exception as e:

                self.logger.error(
                    "Discovery error: %s",
                    e
                )

            hub.sleep(5)

    # ==========================================
    # 7. ECMP FORWARDING
    # ==========================================

    def forward_to_destination(
        self, datapath, src, dst, dst_location, queue_id=0, tcp_dst=None
    ):

        source_switch = datapath.id

        destination_switch, destination_port = dst_location

        try:

            # Calculate all equal-cost shortest paths
            paths = self.network.calculate_paths(
                source_switch,
                destination_switch
            )

            if not paths:

                self.logger.warning(
                    "No path found: %s -> %s",
                    src,
                    dst
                )

                return None

            self.logger.info(
                "ECMP paths %s -> %s: %s",
                src,
                dst,
                paths
            )

            # Collect output ports for each switch
            outputs_by_switch = {}

            for path in paths:

                for i, switch_id in enumerate(path):

                    if i < len(path) - 1:

                        next_switch = path[i + 1]

                        ports = self.link_to_port.get(
                            (switch_id, next_switch)
                        )

                        if ports is None:
                            continue

                        out_port = ports[0]

                    else:

                        out_port = destination_port

                    outputs_by_switch.setdefault(
                        switch_id, set()
                    ).add(out_port)

            # Install forwarding rules
            actions_by_switch = {}

            for switch_id, output_ports in (
                outputs_by_switch.items()
            ):

                dp = self.datapaths.get(switch_id)

                if dp is None:
                    return None

                parser = dp.ofproto_parser

                match_fields = {'eth_src': src, 'eth_dst': dst}

                if tcp_dst is not None:
                    match_fields.update({
                        'eth_type': 0x0800,
                        'ip_proto': 6,
                        'tcp_dst': tcp_dst
                    })

                match = parser.OFPMatch(**match_fields)

                if len(output_ports) > 1:

                    # Multiple equal-cost paths:
                    # install SELECT group

                    group_id = self.install_select_group(
                        dp,
                        src,
                        dst,
                        output_ports,
                        queue_id
                    )

                    actions = [
                        parser.OFPActionSetQueue(queue_id),
                        parser.OFPActionGroup(group_id)
                    ]

                else:

                    # Only one output port

                    out_port = next(
                        iter(output_ports)
                    )

                    actions = [
                        parser.OFPActionSetQueue(queue_id),
                        parser.OFPActionOutput(out_port)
                    ]

                self.add_flow(
                    dp,
                    10,
                    match,
                    actions
                )

                actions_by_switch[switch_id] = actions

            # Return actions for the first packet
            return actions_by_switch.get(
                source_switch
            )

        except Exception as e:

            self.logger.error(
                "ECMP forwarding error: %s",
                e
            )

            return None

    # ==========================================
    # 8. PACKET IN HANDLER
    # ==========================================

    @set_ev_cls(
        ofp_event.EventOFPPacketIn,
        MAIN_DISPATCHER
    )

    def packet_in_handler(self, ev):

        msg = ev.msg

        datapath = msg.datapath

        dpid = datapath.id

        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        in_port = msg.match['in_port']

        pkt = packet.Packet(msg.data)

        eth = pkt.get_protocol(
            ethernet.ethernet
        )

        if eth is None:
            return

        # Ignore LLDP packets
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        src = eth.src
        dst = eth.dst

        # Learn host location
        if in_port in self.host_ports.get(
            dpid, set()
        ):

            self.hosts[src] = (
                dpid,
                in_port
            )

        dst_location = self.hosts.get(dst)

        actions = None

        tcp_pkt = pkt.get_protocol(tcp.tcp)
        tcp_dst = tcp_pkt.dst_port if tcp_pkt else None

        if tcp_dst == 5432:
            queue_id = 1
        elif tcp_dst == 8000:
            queue_id = 2
        else:
            queue_id = 0

        # Destination known
        if dst_location is not None:

            actions = self.forward_to_destination(
                datapath,
                src,
                dst,
                dst_location,
                queue_id,
                tcp_dst
            )

        # Unknown destination: controlled flooding
        if not actions:

            permitted = (
                self.host_ports.get(dpid, set())
                | self.allowed_ports.get(dpid, set())
            )

            actions = [
                parser.OFPActionSetQueue(0)
            ] + [
                parser.OFPActionOutput(port)
                for port in permitted
                if port != in_port
            ]

        if not actions:
            return

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=ofproto.OFP_NO_BUFFER,
            in_port=in_port,
            actions=actions,
            data=msg.data
        )

        datapath.send_msg(out)
