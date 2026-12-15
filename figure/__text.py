"""Text of the figures and tables."""

_TEXT = {
    # Figure 1
    "mapTitle": "Convention locations: {n} conventions in {k} countries (not user locations)",
    "mapNote": (
        "Each circle is a convention at its venue (convention locations, not user locations); circle area"
        " grows with the square root of the number of users mentioning the convention (key below the map)."
        " Equal Earth projection, cropped to the conventions."
    ),
    "sizeLegend": "Users mentioning",
    "sharesTitle": "National representation: share of the {n} conventions and of the {m:,} user–convention links",
    "sharesNote": (
        "The {top} countries with the most user–convention links, the other countries pooled. Log scale: "
        "equal distances are equal ratios."
    ),
    "conventionsShare": "Share of conventions",
    "linksShare": "Share of user–convention links",
    "sharesAxis": "Share (%, log scale)",
    "country": "Country",
    "otherCountries": "Other {n} countries",

    # Figure 2
    "communityTitle": "Following communities and their convention-country interest",
    "communityNote": (
        "Rows: the {top} largest following communities (C1 = largest, found on the following network "
        "only), grouped by the country holding most of their interest, with that country and its share; "
        "right, the users of each community. Columns: the {k} countries with the most interest overall "
        "and the other countries pooled. Cells: P(c | g) / P(c), the community's mean share of mentions "
        "in the country relative to all users; colour on a log2 scale clipped at {low} and {high}; blank "
        "where observed and expected interest are both under {n:g} users."
    ),
    "countryAxis": "Country of the mentioned conventions",
    "communityAxis": "Following community (leading country, share)",
    "communityLabel": "C{rank}  ({country} {share:.0f}%)",
    "users": "Users",
    "enrichment": "Interest relative to all users",

    # Figure 3
    "alignmentTitle": "Community alignment of each network (all users)",
    "alignmentNote": (
        "AMI between the communities of each network and the following communities (C_F); α = 0.25, "
        "Infomap 100 trials, seed 2026. Dashed line: the network without geography; in brackets the "
        "difference from it."
    ),
    "No geography (A0)": "No geography ($A_0$)",
    "Distance, 250 km": "Distance, 250 km",
    "Distance, 500 km": "Distance, 500 km",
    "Country only": "Country only",
    "Country only, US conventions excluded": "Country only, US conventions excluded",
    "Distance, 250 km, US conventions excluded": "Distance, 250 km, US conventions excluded",
    "network": "Network",
    "amiAxis": "AMI with following\ncommunities ($C_F$)",
    "deltaAxis": "ΔAMI × 10³",
    "zero": "ΔAMI = 0 (no geography)",
    "testsTitle": (
        "Permutation tests, all users ({allUsers:,}; left) and US conventions excluded ({noUSA:,} users; "
        "right)"
    ),
    "notTested": "Not tested",
    "notTestedNote": (
        "Not tested: within-country nulls were not run without US conventions (12 of the 38 countries "
        "have one convention and 9 have two, so locations can hardly be shuffled within a country)."
    ),
    "observedDelta": "Observed ΔAMI",
    "nullModelsNote": (
        "Rows: one permutation test per null model, grouped by geographic layer. Null models (convention "
        "locations shuffled): global, among all conventions; popularity-stratified, only among "
        "conventions with similar numbers of mentioning users (k equal-size groups); within-country, only"
        " inside each country. A significant test beside a non-significant one is not itself a "
        "significant difference between them."
    ),
    "testNote": (
        "ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0); one-sided p = (1 + #null ΔAMI ≥ observed) / (n + 1), n = "
        "999 per test; α = 0.25; Infomap 100 trials, seed 2026. Tests of one geographic layer and sample "
        "share the observed networks; the US-excluded tests have their own following communities."
    ),

    # Figure 4
    "mergeTitle": (
        "Merge-split of user pairs under real country labels: merged pairs per split pair (left) and "
        "share of the merged pairs in the same following community (right)"
    ),
    "ratioAxis": "User pairs merged per pair split\nwhen country links are added",
    "sameAxis": "Same-$C_F$ share of merged pairs",
    "allUsers": "All users ({n:,})",
    "noUSA": "US conventions excluded ({n:,} users)",
    "global": "Global",
    "popularity-stratified": "Popularity-stratified, {k} groups",
    "within-country": "Within-country",
    "nullDistribution": "Null distribution ({n} permutations)",
    "nullInterval": "Null 95% interval and median",
    "observedCountry": "Observed (real country labels)",
    "mergeNote": (
        "Country-only layer. User pairs, from the network without geography (C_0) to the one with country"
        " links (C_g): merged = apart before, together after; split = the reverse. Rows: null models "
        "(country labels shuffled), grouped by sample; 999 permutations each."
    ),
    "mergePNote": "Left: p two-sided. Right: p one-sided, (1 + #null ≥ observed) / (n + 1).",

    # Figure 5
    "weightTitle": "Sensitivity to the weight of the geographic layer (α)",
    "weightNote": (
        "Left: all users ({allUsers:,}); right: US conventions excluded ({noUSA:,} users). α = total "
        "convention–convention weight / total user–convention weight; the main analysis uses α = 0.25; "
        "Infomap 100 trials, seed 2026. Rows: (a) Alignment: ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0) of each "
        "geographic layer at the α it was run at (observed networks); without US conventions the 250 km "
        "layer only at α = 0.25. (b) Merging: user pairs merged per pair split from C_0 to C_g; (c) "
        "Selectivity: share of the merged pairs in the same following community; both for the country-only "
        "layer, observed (red) and the global null (country labels shuffled among all conventions, 999 "
        "permutations per α): mean and 95% interval. p of every test in the table of country-only tests "
        "at three α."
    ),
    "alphaAxis": "Weight of the geographic layer, α",
    "mergeRateAxis": "User pairs merged\nper pair split",
    "sameShareAxis": "Same-$C_F$ share\nof merged pairs",
    "countryObserved": "Country only (observed)",
    "globalNull": "Global null, mean and 95% interval",

    # Tables (4.5 robustness)
    "permutationTable": "Permutation tests of ΔAMI under each null model",
    "stabilityTable": "Infomap stability over 10 seeds (100 trials each)",
    "mergeTable": "Merge–split statistics of every geographic layer and null model",
    "alphaTable": "Sensitivity to the weight of the geographic layer (α), observed networks",
    "alphaNote": (
        "α = total convention–convention weight / total user–convention weight; the main analysis uses α "
        "= 0.25. Same data, kernels and Infomap settings (100 trials, seed 2026) at every α; C_F and C_0 "
        "do not depend on α. Observed networks only, no permutations. US-excluded rows have their own C_F"
        " and C_0: compare trends, not levels."
    ),
    "amiGeoColumn": "AMI(C_F, C_g)",
    "alphaTestTable": "Country-only permutation tests at three weights of the geographic layer (α), global null",
    "alphaTestNote": (
        "999 global permutations per test (country labels shuffled among all conventions); the α = 0.25 "
        "rows are the main tests. ΔAMI and same-C_F p one-sided (greater), merged ÷ split p two-sided; "
        "0.001 is the smallest possible p. US-excluded rows have their own C_F and C_0."
    ),
    "deltaP": "ΔAMI p (one-sided)",
    "ratioP": "Merged ÷ split p (two-sided)",
    "sameP": "Same-C_F p (one-sided)",
    "layer": "Geographic layer",
    "sample": "Sample",
    "nullModel": "Null model",
    "allSample": "All users",
    "noUSASample": "US conventions excluded",
    "usersColumn": "Users",
    "conventionsColumn": "Conventions",
    "deltaColumn": "ΔAMI (×10³)",
    "nullMeanColumn": "Null mean (×10³)",
    "nullIntervalColumn": "Null 95% interval (×10³)",
    "pOneSided": "p (one-sided)",
    "pTwoSided": "p (two-sided)",
    "networkColumn": "Network",
    "following": "Following network ($C_F$)",
    "communitiesColumn": "Communities (min–max)",
    "amiSeedColumn": "AMI with C_F, mean (SD)",
    "deltaSeedColumn": "ΔAMI (×10³), mean [min, max]",
    "positiveColumn": "Seeds with ΔAMI > 0",
    "agreementColumn": "AMI between seeds, mean (min)",
    "transitionColumn": "Communities C_0 → C_g",
    "retainedColumn": "Pairs retained (%)",
    "ratioColumn": "Merged ÷ split",
    "ratioNullColumn": "Null mean",
    "sameColumn": "Merged pairs in the same C_F community (%)",
    "sameNullColumn": "Null mean (%)",
    "permutationNote": (
        "ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0); 999 permutations per test; p = (1 + #null ≥ observed) / "
        "1000, so 0.001 is the smallest possible value. Global: locations (country labels) shuffled among"
        " all conventions; popularity-stratified: shuffled only among conventions with similar numbers of"
        " mentioning users (k equal-size groups); within-country: shuffled only inside each country. "
        "Tests on the same layer and sample share the observed networks. US-excluded runs have their own "
        "C_F, so compare ΔAMI and p, not AMI."
    ),
    "stabilityNote": (
        "Seeds {seeds}; every network run with 100 Infomap trials, as in the permutation tests. AMI "
        "between seeds: over all {pairs} seed pairs. ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0) within the same"
        " seed."
    ),
    "mergeTableNote": (
        "User pairs from C_0 (no geography) to C_g (with the geographic layer): retained = together in "
        "both, split = together only in C_0, merged = together only in C_g. 999 permutations per null "
        "model; merged ÷ split two-sided p, same-C_F share one-sided p (greater). The 500 km layer was "
        "tested within countries only."
    )
}

def text(
    key: str,
    **values
) -> str:
    return _TEXT[key].format(**values)
