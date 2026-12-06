from path_computation import PathComputation

# Create path computation object
pc = PathComputation()

# Data Center switches
switches = [1, 2, 17, 18, 19]

# Spine-Leaf connections
links = [
    (1, 17),
    (1, 18),
    (1, 19),
    (2, 17),
    (2, 18),
    (2, 19)
]

# Update network topology
pc.update_topology(switches, links)

# Calculate all equal-cost paths
paths = pc.calculate_paths(17, 19)

print("ECMP paths between Leaf1 and Leaf3:")

for i, path in enumerate(paths, 1):
    print(f"Path {i}: {path}")

print(f"\nNumber of equal-cost paths: {len(paths)}")
