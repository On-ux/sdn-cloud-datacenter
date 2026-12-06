import networkx as nx


class PathComputation:

    def __init__(self):
        self.graph = nx.Graph()

    def update_topology(self, switches, links):
        self.graph.clear()
        self.graph.add_nodes_from(switches)
        self.graph.add_edges_from(links)

    def calculate_paths(self, source, destination):
        try:
            paths = list(
                nx.all_shortest_paths(
                    self.graph,
                    source=source,
                    target=destination
                )
            )

            return paths

        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    def calculate_path(self, source, destination):
        paths = self.calculate_paths(source, destination)

        if paths:
            return paths[0]

        return None
