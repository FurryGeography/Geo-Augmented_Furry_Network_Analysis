from dataclasses import dataclass

# Output folder inside the data path; every run is saved to Analysis/<runName>
FOLDER = "Analysis"

@dataclass(frozen=True)
class __FILES:
    communities: str = "user_communities.csv"               # community of every V* user in every network
    conventionCommunities: str = "convention_communities.csv" # community of every convention node
    permutations: str = "spatial_permutations.csv"          # AMI and ΔAMI of every permutation
    summary: str = "analysis_summary.json"                  # network sizes, AMI, ΔAMI, permutation p-value
    kernel: str = "geographic_kernel.csv"                   # K, convention x convention
    seedResults: str = "seed_results.csv"                   # seed stability: one row per seed and network
    seedSummary: str = "seed_summary.csv"                   # seed stability: mean, sd, range per network
    partitionAgreement: str = "partition_agreement.csv"     # seed stability: AMI between two seeds' partitions
    mergeSplit: str = "merge_split_summary.csv"             # merge-split: one row per run (C_0 vs C_g)
    mergeSplitBaseline: str = "merge_split_baseline_communities.csv"     # merge-split: per C_0 community
    mergeSplitGeographic: str = "merge_split_geographic_communities.csv" # merge-split: per C_g community
    mergeSplitNull: str = "merge_split_null.csv"            # merge-split: observed vs permutation null
    mergeSplitPermutations: str = "merge_split_permutations.csv" # in a run folder: merge-split per permutation
    alphaSensitivity: str = "alpha_sensitivity.csv"        # alpha sensitivity: one row per layer and alpha
    alphaCommunities: str = "alpha_communities.csv"         # alpha sensitivity: C_g of every user, layer, alpha
FILES = __FILES()

# Mean Earth radius, km
EARTH_KM = 6371.0088

# Defaults
BANDWIDTH_KM = 500.0    # K = exp(-distance / bandwidth)
ALPHA = 0.25            # total convention-convention weight / total user-convention weight
TRIALS = 100            # Infomap trials per network (every permutation too), the best one is kept;
                        # 100 converges to the same partitions for every seed (seed_stability)
SEED = 2026
PERMUTATION_SEED = 888  # permutations use seed + PERMUTATION_SEED
POPULARITY_STRATA = 5   # popularity-stratified permutation: equal-size groups of conventions
                        # ranked by distinct mentioning users
STABILITY_TRIALS = 100  # Infomap trials per network when checking seed stability
STABILITY_SEEDS = 10    # seeds SEED, SEED + 1, ... checked
