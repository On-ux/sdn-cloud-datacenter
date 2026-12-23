#!/usr/bin/env python3

from mininet.topo import Topo
from mininet.net import Mininet
from mininet.node import RemoteController, OVSSwitch
from mininet.cli import CLI
from mininet.log import setLogLevel, info


class DataCenterTopo(Topo):

    def build(self):

        # Spine switches
        spine1 = self.addSwitch(
            's1', dpid='0000000000000011',
            protocols='OpenFlow13'
        )

        spine2 = self.addSwitch(
            's2', dpid='0000000000000013',
            protocols='OpenFlow13'
        )

        # Leaf switches
        leaf1 = self.addSwitch(
            's3', dpid='0000000000000012',
            protocols='OpenFlow13'
        )

        leaf2 = self.addSwitch(
            's4', dpid='0000000000000001',
            protocols='OpenFlow13'
        )

        leaf3 = self.addSwitch(
            's5', dpid='0000000000000002',
            protocols='OpenFlow13'
        )

        # Spine-Leaf connections
        for spine in [spine1, spine2]:
            for leaf in [leaf1, leaf2, leaf3]:
                self.addLink(spine, leaf)

        # Hosts
        hosts = [
            ('h1', '10.0.0.1/24', leaf1),
            ('h2', '10.0.0.2/24', leaf1),
            ('h3', '10.0.0.3/24', leaf2),
            ('h4', '10.0.0.4/24', leaf2),
            ('h5', '10.0.0.5/24', leaf3),
            ('h6', '10.0.0.6/24', leaf3),
        ]

        for name, ip, leaf in hosts:
            host = self.addHost(name, ip=ip)
            self.addLink(host, leaf)


def run():

    topo = DataCenterTopo()

    net = Mininet(
        topo=topo,
        controller=None,
        switch=OVSSwitch,
        autoSetMacs=True
    )

    net.addController(
        'c0',
        controller=RemoteController,
        ip='127.0.0.1',
        port=6633
    )

    info('\n*** Starting Data Center Network\n')
    net.start()

    info('\n*** Testing network connectivity\n')
    CLI(net)

    net.stop()


if __name__ == '__main__':
    setLogLevel('info')
    run()
