"""Text of the figures in English and Chinese."""
from typing import Literal

LANGUAGE = Literal["en", "zh"]

_TEXT = {
    # Figure 1
    "mapTitle": {
        "en": "Convention locations: {n} conventions in {k} countries (not user locations)",
        "zh": "兽展举办地点：{k} 个国家的 {n} 个兽展（非用户所在地）"
    },
    "sizeLegend": {"en": "Users mentioning", "zh": "提及用户数"},
    "sharesTitle": {
        "en": "National representation: share of the {n} conventions and of the {m:,} user–convention links",
        "zh": "国家代表性：{n} 个兽展与 {m:,} 条用户—兽展关系中的占比"
    },
    "conventionsShare": {"en": "Share of conventions", "zh": "兽展占比"},
    "linksShare": {"en": "Share of user–convention links", "zh": "用户—兽展关系占比"},
    "sharesAxis": {"en": "Share (%, log scale)", "zh": "占比（%，对数坐标）"},
    "country": {"en": "Country", "zh": "国家"},
    "otherCountries": {"en": "Other {n} countries", "zh": "其他 {n} 个国家"},

    # Figure 2
    "countryAxis": {"en": "Country of the mentioned conventions", "zh": "被提及兽展的举办国家"},
    "communityAxis": {
        "en": "Following community (share of its interest in the leading country)",
        "zh": "关注社区（主导国家的兴趣占比）"
    },
    "communityLabel": {"en": "C{rank}  ({country} {share:.0f}%)", "zh": "C{rank}（{country} {share:.0f}%）"},
    "users": {"en": "Users", "zh": "用户数"},
    "enrichment": {
        "en": "Interest relative to all users, P(c | g) / P(c)   (blank: under {n:g} users of observed and expected interest)",
        "zh": "相对全体用户的兴趣富集度 P(c | g) / P(c)（空白：观测与期望兴趣均不足 {n:g} 名用户）"
    },

    # Figure 3
    "alignmentTitle": {
        "en": "Community alignment of each network (all users)",
        "zh": "各网络与关注社区的一致性（全部用户）"
    },
    "No geography (A0)": {"en": "No geography ($A_0$)", "zh": "无地理信息（$A_0$）"},
    "Distance, 250 km": {"en": "Distance, 250 km", "zh": "距离核，250 km"},
    "Distance, 500 km": {"en": "Distance, 500 km", "zh": "距离核，500 km"},
    "Country only": {"en": "Country only", "zh": "仅国家"},
    "Country only, US conventions excluded": {
        "en": "Country only, US conventions excluded", "zh": "仅国家，排除美国兽展"
    },
    "network": {"en": "Network", "zh": "网络"},
    "amiAxis": {"en": "AMI with following communities ($C_F$)", "zh": r"与关注社区（$C_F$）的 $\mathrm{{AMI}}$"},
    "deltaAxis": {"en": "ΔAMI × 10³", "zh": "ΔAMI × 10³"},
    "zero": {"en": "ΔAMI = 0 (no geography)", "zh": "ΔAMI = 0（无地理信息）"},
    "testsAllTitle": {"en": "Permutation tests, all users ({n:,})", "zh": "置换检验：全部用户（{n:,} 名）"},
    "testsNoUSATitle": {
        "en": "Permutation tests, US conventions excluded ({n:,} users)",
        "zh": "置换检验：排除美国兽展（{n:,} 名用户）"
    },
    "observedDelta": {"en": "Observed ΔAMI", "zh": "观测 ΔAMI"},
    "nullDefinitions": {
        "en": "Null models (locations shuffled)\n"
              "Global: among all conventions\n"
              "Popularity-stratified: only among conventions\n"
              "   with similar numbers of mentioning users\n"
              "Within-country: only inside each country",
        "zh": "零模型（打乱兽展位置）\n"
              "全球置换：在全部兽展之间\n"
              "流行度分层置换：仅在提及用户数\n"
              "   相近的兽展之间\n"
              "国家内置换：仅在同一国家内部"
    },
    "testNote": {
        "en": "ΔAMI = AMI($C_F$, $C_g$) − AMI($C_F$, $C_0$); one-sided p = (1 + #null ΔAMI ≥ observed) / (n + 1), n = 999 per test; "
              "α = 0.25; Infomap 100 trials, seed 2026.\n"
              "Tests of one geographic layer and sample share the observed networks; the US-excluded tests have their own "
              "following communities.",
        "zh": "ΔAMI = AMI($C_F$, $C_g$) − AMI($C_F$, $C_0$)\n"
              "单侧 p = (1 + 零模型 ΔAMI ≥ 观测值的次数) / (n + 1)，每项检验 n = 999；α = 0.25；Infomap 100 trials，种子 2026。\n"
              "同一地理层与样本的检验共用观测网络；排除美国的检验重新划分了关注社区。"
    },

    # Figure 4
    "ratioTitle": {"en": "Merged pairs per split pair", "zh": "合并用户对与分裂用户对之比"},
    "sameTitle": {
        "en": "Newly merged pairs in the same following community",
        "zh": "新合并用户对中同属一个关注社区的比例"
    },
    "ratioAxis": {"en": "Merged ÷ split user pairs", "zh": "合并用户对数 ÷ 分裂用户对数"},
    "sameAxis": {"en": "Share of merged pairs in the same $C_F$ community", "zh": r"同属一个$C_F$社区的合并用户对占比"},
    "allUsers": {"en": "All users ({n:,})", "zh": "全部用户（{n:,} 名）"},
    "noUSA": {"en": "US conventions excluded ({n:,} users)", "zh": "排除美国兽展（{n:,} 名用户）"},
    "global": {"en": "Global", "zh": "全球置换"},
    "popularity-stratified": {"en": "Popularity-stratified, {k} groups", "zh": "流行度分层置换，{k} 组"},
    "within-country": {"en": "Within-country", "zh": "国家内置换"},
    "nullDistribution": {"en": "Null distribution ({n} permutations)", "zh": "零模型分布（{n} 次置换）"},
    "nullInterval": {"en": "Null 95% interval and median", "zh": "零模型 95% 区间与中位数"},
    "observedCountry": {"en": "Observed (real country labels)", "zh": "观测值（真实国家标签）"},
    "mergeNote": {
        "en": "Country-only layer. User pairs, from the network without geography to the one with country links: "
              "merged = apart before, together after; split = the reverse.\n"
              "p: a two-sided; b one-sided, (1 + #null ≥ observed) / (n + 1).",
        "zh": "仅国家地理层。用户对由无地理信息网络到加入国家联系的网络：合并 = 之前分属不同社区、之后同属一个社区；分裂相反。\n"
              "p：a 为双侧；b 为单侧，(1 + 零模型 ≥ 观测值的次数) / (n + 1)。"
    },

    # Tables (4.5 robustness)
    "permutationTable": {
        "en": "Permutation tests of ΔAMI under each null model",
        "zh": "各零模型下 ΔAMI 的置换检验"
    },
    "stabilityTable": {
        "en": "Infomap stability over 10 seeds (100 trials each)",
        "zh": "Infomap 在 10 个随机种子下的稳定性（每个种子 100 trials）"
    },
    "mergeTable": {
        "en": "Merge–split statistics of every geographic layer and null model",
        "zh": "各地理层与零模型的合并—分裂统计"
    },
    "layer": {"en": "Geographic layer", "zh": "地理层"},
    "sample": {"en": "Sample", "zh": "样本"},
    "nullModel": {"en": "Null model", "zh": "零模型"},
    "allSample": {"en": "All users", "zh": "全部用户"},
    "noUSASample": {"en": "US conventions excluded", "zh": "排除美国兽展"},
    "usersColumn": {"en": "Users", "zh": "用户数"},
    "conventionsColumn": {"en": "Conventions", "zh": "兽展数"},
    "deltaColumn": {"en": "ΔAMI (×10³)", "zh": "ΔAMI（×10³）"},
    "nullMeanColumn": {"en": "Null mean (×10³)", "zh": "零模型均值（×10³）"},
    "nullIntervalColumn": {"en": "Null 95% interval (×10³)", "zh": "零模型 95% 区间（×10³）"},
    "pOneSided": {"en": "p (one-sided)", "zh": "单侧 p"},
    "pTwoSided": {"en": "p (two-sided)", "zh": "双侧 p"},
    "networkColumn": {"en": "Network", "zh": "网络"},
    "following": {"en": "Following network ($C_F$)", "zh": "关注网络（$C_F$）"},
    "communitiesColumn": {"en": "Communities (min–max)", "zh": "社区数（最小—最大）"},
    "amiSeedColumn": {"en": "AMI with C_F, mean (SD)", "zh": "与 C_F 的 AMI，均值（标准差）"},
    "deltaSeedColumn": {"en": "ΔAMI (×10³), mean [min, max]", "zh": "ΔAMI（×10³），均值 [最小, 最大]"},
    "positiveColumn": {"en": "Seeds with ΔAMI > 0", "zh": "ΔAMI > 0 的种子数"},
    "agreementColumn": {"en": "AMI between seeds, mean (min)", "zh": "种子间 AMI，均值（最小）"},
    "transitionColumn": {"en": "Communities C_0 → C_g", "zh": "社区数 C_0 → C_g"},
    "retainedColumn": {"en": "Pairs retained (%)", "zh": "保留用户对（%）"},
    "ratioColumn": {"en": "Merged ÷ split", "zh": "合并 ÷ 分裂"},
    "ratioNullColumn": {"en": "Null mean", "zh": "零模型均值"},
    "sameColumn": {"en": "Merged pairs in the same C_F community (%)", "zh": "合并用户对同属 C_F 社区（%）"},
    "sameNullColumn": {"en": "Null mean (%)", "zh": "零模型均值（%）"},
    "permutationNote": {
        "en": "ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0); 999 permutations per test; p = (1 + #null ≥ observed) / 1000, "
              "so 0.001 is the smallest possible value. Global: locations (country labels) shuffled among all conventions; "
              "popularity-stratified: shuffled only among conventions with similar numbers of mentioning users (k equal-size groups); "
              "within-country: shuffled only inside each country. Tests on the same layer and sample share the observed networks. "
              "US-excluded runs have their own C_F, so compare ΔAMI and p, not AMI.",
        "zh": "ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0)；每项检验 999 次置换；p = (1 + 零模型 ≥ 观测值的次数) / 1000，"
              "最小可能值为 0.001。全球置换：在全部兽展之间打乱位置（国家标签）；流行度分层置换：仅在提及用户数相近的兽展之间打乱"
              "（k 个等规模组）；国家内置换：仅在同一国家内部打乱。同一地理层与样本的检验共用观测网络。排除美国的检验重新计算了 C_F，"
              "应比较 ΔAMI 与 p，而非 AMI。"
    },
    "stabilityNote": {
        "en": "Seeds {seeds}; every network run with 100 Infomap trials, as in the permutation tests. AMI between seeds: "
              "over all {pairs} seed pairs. ΔAMI = AMI(C_F, C_g) − AMI(C_F, C_0) within the same seed.",
        "zh": "种子 {seeds}；每个网络均使用 100 次 Infomap trials，与置换检验一致。种子间 AMI：基于全部 {pairs} 对种子。"
              "ΔAMI = 同一种子下的 AMI(C_F, C_g) − AMI(C_F, C_0)。"
    },
    "mergeTableNote": {
        "en": "User pairs from C_0 (no geography) to C_g (with the geographic layer): retained = together in both, split = together "
              "only in C_0, merged = together only in C_g. 999 permutations per null model; merged ÷ split two-sided p, "
              "same-C_F share one-sided p (greater). The 500 km layer was tested within countries only.",
        "zh": "用户对由 C_0（无地理信息）到 C_g（加入地理层）：保留 = 两者中均同属一个社区；分裂 = 仅在 C_0 中同属；"
              "合并 = 仅在 C_g 中同属。每个零模型 999 次置换；合并 ÷ 分裂为双侧 p，同属 C_F 比例为单侧 p（大于）。"
              "500 km 地理层仅做了国家内置换。"
    }
}

# Chinese country names (English names are in constant.COUNTRY_NAMES)
_COUNTRY_ZH = {
    "USA": "美国", "UK": "英国", "Canada": "加拿大", "Germany": "德国", "Sweden": "瑞典",
    "Australia": "澳大利亚", "Japan": "日本", "Mexico": "墨西哥", "Taiwan": "中国台湾",
    "Austria": "奥地利", "Spain": "西班牙", "France": "法国", "Thailand": "泰国", "Poland": "波兰",
    "Norway": "挪威", "Belgium": "比利时", "Ireland": "爱尔兰", "Brazil": "巴西", "Italy": "意大利",
    "Philippines": "菲律宾", "Chile": "智利", "Czech Republic": "捷克", "Netherlands": "荷兰",
    "Argentina": "阿根廷", "Slovenia": "斯洛文尼亚", "Switzerland": "瑞士", "South Korea": "韩国",
    "Malaysia": "马来西亚", "Vietnam": "越南", "South Africa": "南非", "Ukraine": "乌克兰",
    "Singapore": "新加坡", "Hungary": "匈牙利", "Colombia": "哥伦比亚", "Estonia": "爱沙尼亚",
    "New Zealand": "新西兰", "Indonesia": "印度尼西亚", "China": "中国", "Slovakia": "斯洛伐克"
}

def text(
    key: str,
    language: LANGUAGE,
    **values
) -> str:
    return _TEXT[key][language].format(**values)
