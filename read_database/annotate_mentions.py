"""
Hand check of the user-convention pairs (problem: how precise is the approximate matching?).

B (approximate, 54,169 pairs) = B_strict (39,251 pairs found by a convention's name)
+ 14,918 pairs found only by a bare abbreviation (MFF, FWA, ANE, TFF, ASC, ANW, AWU).
A pair is the unit checked: it is correct if at least one of its posts refers to the convention.

mentionAnnotationSample draws a stratified random sample of pairs and writes a sheet to label by
hand; mentionPrecision reads the labels back and estimates the precision of B, B_strict and the
abbreviation-only pairs, with intervals.

Strata
    abbreviation-only pairs: one stratum per ambiguous abbreviation (MFF, FWA, ANE, TFF) and one
        for the rest (ASC, ANW, AWU); the posts shown are the abbreviation posts.
    B_strict pairs: by how many V* users mention the convention (high >= 500, middle 50-499,
        low < 50); the posts shown are the name posts.
Every stratum gets the same number of pairs; estimates weight each stratum by its share of pairs.
"""
import os, re
import numpy as np
import pandas as pd
from typing import cast

from setting.mytype import PATHS
from Fur_con.constant import FOLDER as CON_FOLDER, FILES as CON_FILES
from .constant import (
    FOLDER, FILES, TEXT_SQL, ANNOTATION_ABBREVIATIONS, ANNOTATION_FREQUENCY,
    ANNOTATION_PER_STRATUM, ANNOTATION_POSTS, ANNOTATION_SEED
)
from .connect import connectDatabase

LABELS = {"1": 1, "0": 0, "?": np.nan}

def mentionAnnotationSample(
    dbPath: PATHS,
    dataPath: PATHS,
    perStratum: int = ANNOTATION_PER_STRATUM,
    postsPerPair: int = ANNOTATION_POSTS,
    seed: int = ANNOTATION_SEED,
    overwrite: bool = False
) -> pd.DataFrame:
    """
    Stratified random sample of user-convention pairs for checking by hand.

    Saved to Data/Network/check:
        mention_annotation.xlsx: the sheet to label, rows in random order, strata hidden.
            For every pair: convention, its location and dates, up to postsPerPair of the pair's
            posts (random; the matched text in 【】; links to bsky.app) and an empty label column.
            label: 1 = the pair's posts refer to this convention (any edition, any attitude:
            going, not going, selling a badge, a photo from it ...), 0 = none of them does
            (another meaning, another event), ? = cannot tell. label_2 is for a second person
            (optional, for agreement).
        mention_annotation_key.csv: stratum and pair of every sample_id, kept apart so the
            labeller does not see the stratum.
    Refuses to replace an existing sheet (it may hold labels) unless overwrite=True.
    Returns the key.
    """
    checkDir = os.path.join(dataPath, FOLDER, FILES.checkFolder)
    sheetPath = os.path.join(checkDir, FILES.annotation)
    keyPath = os.path.join(checkDir, FILES.annotationKey)
    if not overwrite and (os.path.exists(sheetPath) or os.path.exists(keyPath)):
        raise FileExistsError(
            f"{sheetPath} already exists and may hold labels; pass overwrite=True to draw a new sample."
        )
    os.makedirs(checkDir, exist_ok=True)

    pairs, posts, conventions = _pairsAndPosts(dataPath)
    rng = np.random.default_rng(seed)

    # Same number of pairs from every stratum, in a fixed order
    chosen = []
    for stratum, members in pairs.groupby("stratum", sort=True):
        idx = rng.choice(len(members), size=min(perStratum, len(members)), replace=False)
        chosen.append(members.iloc[np.sort(idx)])
    sample = pd.concat(chosen, ignore_index=True)
    sample = sample.iloc[rng.permutation(len(sample))].reset_index(drop=True)
    sample.insert(0, "sample_id", [f"S{i + 1:03d}" for i in range(len(sample))])

    # Up to postsPerPair posts of every pair: abbreviation posts for abbreviation-only pairs,
    # name posts for B_strict pairs
    shown = []
    for r in sample.itertuples():
        own = posts[
            (posts["uid"] == r.uid)
            & (posts["convention_id"] == r.convention_id)
            & (posts["sfw_only"] == (1 if r.match == "abbreviation" else 0))
        ]
        idx = rng.choice(len(own), size=min(postsPerPair, len(own)), replace=False)
        shown.append(own.iloc[np.sort(idx)].assign(sample_id=r.sample_id))
    shown = pd.concat(shown, ignore_index=True)

    text = _postText(dbPath, shown["uri"].unique())
    shown["text"] = [
        _highlight(text.get(u, ""), cast(str, m)) for u, m in zip(shown["uri"], shown["matched_text"])
    ]
    shown["link"] = shown["uri"].map(_bskyLink)

    key = sample.merge(
        shown.groupby("sample_id").size().rename("posts_shown"), on="sample_id"
    ).merge(
        pairs.groupby("stratum").size().rename("stratum_pairs"), on="stratum"
    )[[
        "sample_id", "stratum", "match", "uid", "did", "convention_id", "n_posts",
        "n_posts_strict", "posts_shown", "stratum_pairs"
    ]]
    key.to_csv(keyPath, index=False, encoding="utf-8-sig")

    _writeSheet(sheetPath, sample, shown, conventions, postsPerPair)
    print(
        f"{len(sample)} pairs ({key.groupby('stratum').size().to_dict()}) "
        f"with {len(shown)} posts -> {sheetPath}"
    )

    return key

def mentionPrecision(
    dataPath: PATHS,
    draws: int = 100_000,
    seed: int = ANNOTATION_SEED
) -> pd.DataFrame:
    """
    Precision of the matching from the labelled sheet (mentionAnnotationSample).

    Per stratum: labelled pairs, correct pairs, precision with a 95% Jeffreys interval
    (Beta(x + 1/2, n - x + 1/2), well behaved at 0 and 1). For B, B_strict and the
    abbreviation-only pairs: the strata weighted by their share of pairs, with an interval from
    `draws` draws of every stratum's Jeffreys distribution combined with the same weights.
    Main estimate: "?" left out. Conservative: "?" counted as wrong.
    If label_2 is filled for some pairs, also the agreement and Cohen's kappa of the two labels.

    Saved to Data/Network/check/mention_precision.csv. Returns that table.
    """
    checkDir = os.path.join(dataPath, FOLDER, FILES.checkFolder)
    key = pd.read_csv(os.path.join(checkDir, FILES.annotationKey), encoding="utf-8-sig")
    sheet = pd.read_excel(
        os.path.join(checkDir, FILES.annotation), sheet_name="label", dtype=str
    )
    labels = sheet[["sample_id", "label", "label_2"]].copy()
    for column in ("label", "label_2"):
        raw = labels[column].fillna("").str.strip().str.replace(".0", "", regex=False)
        bad = sorted(set(raw) - set(LABELS) - {""})
        if bad:
            raise ValueError(f"{column}: use 1, 0 or ?, not {bad}.")
        labels[column + "_raw"] = raw
    data = key.merge(labels, on="sample_id", how="left")
    if data["label_raw"].isna().any():
        raise ValueError("Some sample_id of the key are missing from the sheet.")

    filled = data[data["label_raw"] != ""]
    missing = len(data) - len(filled)
    if missing:
        print(f"{missing} of {len(data)} pairs have no label yet; they are left out.")

    rng = np.random.default_rng(seed)
    weights = data.groupby("stratum")["stratum_pairs"].first()
    rows = []
    for rule, unsure in (("main", None), ("conservative", 0)):
        # 1 / 0 per labelled pair; "?" left out (main) or wrong (conservative)
        y = filled["label_raw"].map(LABELS)
        if unsure is not None:
            y = y.fillna(unsure)
        scored = filled.assign(y=y).dropna(subset=["y"])
        counts = scored.groupby("stratum")["y"].agg(["size", "sum"]).reindex(weights.index, fill_value=0)
        sampled = {
            s: rng.beta(counts.loc[s, "sum"] + 0.5, counts.loc[s, "size"] - counts.loc[s, "sum"] + 0.5, draws)
            for s in weights.index
        }
        for s in weights.index:
            n, x = int(counts.loc[s, "size"]), int(counts.loc[s, "sum"])
            rows.append({
                "rule": rule, "set": s, "kind": "stratum", "pairs": int(weights[s]),
                "labelled": n, "correct": x, "unsure": int((filled.loc[filled["stratum"] == s, "label_raw"] == "?").sum()),
                "precision": x / n if n else np.nan,
                "ci_low": float(np.quantile(sampled[s], 0.025)), "ci_high": float(np.quantile(sampled[s], 0.975))
            })
        for name, members in _SETS.items():
            members = [s for s in weights.index if s.startswith(members)]
            w = weights[members] / weights[members].sum()
            draw = sum(w[s] * sampled[s] for s in members)
            n = int(counts.loc[members, "size"].sum())
            precision = float(sum(
                w[s] * counts.loc[s, "sum"] / counts.loc[s, "size"] for s in members if counts.loc[s, "size"]
            )) if (counts.loc[members, "size"] > 0).all() else np.nan
            rows.append({
                "rule": rule, "set": name, "kind": "weighted", "pairs": int(weights[members].sum()),
                "labelled": n, "correct": int(counts.loc[members, "sum"].sum()),
                "unsure": int((filled.loc[filled["stratum"].isin(members), "label_raw"] == "?").sum()),
                "precision": precision,
                "ci_low": float(np.quantile(draw, 0.025)), "ci_high": float(np.quantile(draw, 0.975))
            })
    result = pd.DataFrame(rows)
    result["wrong_pairs_estimate"] = (1 - result["precision"]) * result["pairs"]

    # Agreement of two labellers
    both = filled[filled["label_2_raw"] != ""]
    if len(both):
        a, b = both["label_raw"], both["label_2_raw"]
        observed = float((a == b).mean())
        expected = float(sum(a.value_counts(normalize=True).get(k, 0) * b.value_counts(normalize=True).get(k, 0) for k in LABELS))
        kappa = (observed - expected) / (1 - expected) if expected < 1 else np.nan
        result = pd.concat([result, pd.DataFrame([{
            "rule": "agreement", "set": "label vs label_2", "kind": "agreement",
            "labelled": len(both), "precision": observed, "cohen_kappa": kappa
        }])], ignore_index=True)

    result.to_csv(os.path.join(checkDir, FILES.precision), index=False, encoding="utf-8-sig")
    main = result[(result["rule"] == "main") & (result["kind"] == "weighted")]
    for r in main.itertuples():
        print(f"{r.set}: precision {r.precision:.3f} [{r.ci_low:.3f}, {r.ci_high:.3f}] ({r.labelled} pairs labelled)")

    return result

# Sets estimated from the strata: name -> stratum name prefix(es)
_SETS = {
    "B (approximate)": ("abbreviation", "name"),
    "B_strict": ("name",),
    "abbreviation-only pairs": ("abbreviation",)
}

# V* pairs with their stratum, and the mention posts of V* users
def _pairsAndPosts(
    dataPath: PATHS
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    loadDir = os.path.join(dataPath, FOLDER)
    users = pd.read_parquet(os.path.join(loadDir, FILES.users), columns=["uid", "did"])
    pairs = pd.read_parquet(
        os.path.join(loadDir, FILES.userConvention),
        columns=["uid", "convention_id", "n_posts", "n_posts_strict"]
    ).merge(users, on="uid")
    conventions = pd.read_csv(os.path.join(loadDir, FILES.conventions), encoding="utf-8-sig")
    aliases = pd.read_csv(
        os.path.join(dataPath, CON_FOLDER, CON_FILES.aliases), encoding="utf-8-sig", keep_default_na=False
    )

    pairs["match"] = np.where(pairs["n_posts_strict"] > 0, "name", "abbreviation")
    abbreviation = {c: a for a, c in ANNOTATION_ABBREVIATIONS.items()}
    unknown = set(pairs.loc[pairs["match"] == "abbreviation", "convention_id"]) - set(abbreviation)
    other = "abbreviation: other (" + ", ".join(
        sorted(aliases.loc[aliases["convention_id"].isin(unknown) & (aliases["sfw_only"] == 1), "pattern"]
               .str.extract(r"\\b([A-Z]{2,5})\\b", expand=False).dropna().unique())
    ) + ")"
    users_per = pairs["convention_id"].map(conventions.set_index("convention_id")["n_users"])
    high, low = ANNOTATION_FREQUENCY
    frequency = np.where(
        users_per >= high, f"name: high (>= {high} users)",
        np.where(users_per >= low, f"name: middle ({low}-{high - 1} users)", f"name: low (< {low} users)")
    )
    pairs["stratum"] = np.where(
        pairs["match"] == "abbreviation",
        pairs["convention_id"].map(lambda c: f"abbreviation: {abbreviation[c]}" if c in abbreviation else other),
        frequency
    )

    posts = pd.read_parquet(
        os.path.join(loadDir, FILES.mentions),
        columns=["uri", "author_did", "convention_id", "alias_id", "matched_text"]
    ).merge(
        users.rename(columns={"did": "author_did"}), on="author_did"
    ).merge(aliases[["alias_id", "sfw_only"]], on="alias_id")

    return pairs, posts, conventions

# Post text as the matcher saw it (accents stripped, hashtags added)
def _postText(
    dbPath: PATHS,
    uris: np.ndarray
) -> dict[str, str]:
    con = connectDatabase(dbPath)
    con.register("uri_df", pd.DataFrame({"uri": uris}))
    text = con.execute(
        f"SELECT p.uri, {TEXT_SQL} AS txt FROM posts p JOIN uri_df USING (uri)"
    ).df()
    con.close()

    return dict(zip(text["uri"], text["txt"]))

# Matched text in 【】 (case-sensitive first, as bare abbreviations are)
def _highlight(
    text: str,
    matched: str
) -> str:
    for flags in (0, re.I):
        pattern = re.compile(re.escape(matched), flags)
        if pattern.search(text):
            return pattern.sub(lambda m: f"【{m.group(0)}】", text)
    return text

# at://did/app.bsky.feed.post/rkey -> https://bsky.app/profile/did/post/rkey
def _bskyLink(
    uri: str
) -> str:
    m = re.match(r"at://([^/]+)/app\.bsky\.feed\.post/([^/]+)$", uri)
    return f"https://bsky.app/profile/{m.group(1)}/post/{m.group(2)}" if m else uri

def _writeSheet(
    path: str,
    sample: pd.DataFrame,
    shown: pd.DataFrame,
    conventions: pd.DataFrame,
    postsPerPair: int
) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    info = conventions.set_index("convention_id")
    rows = []
    for r in sample.itertuples():
        c = info.loc[r.convention_id]
        row = {
            "sample_id": r.sample_id,
            "convention": c["name"],
            "location": ", ".join(str(v) for v in (c.get("location"), c.get("country")) if pd.notna(v)),
            "dates": c.get("rep_start_date") if pd.notna(c.get("rep_start_date")) else "",
            "label": "", "label_2": "", "note": ""
        }
        own = shown[shown["sample_id"] == r.sample_id]
        for i in range(postsPerPair):
            row[f"post_{i + 1}"] = own["text"].iloc[i] if i < len(own) else ""
            row[f"link_{i + 1}"] = own["link"].iloc[i] if i < len(own) else ""
        rows.append(row)
    columns = (
        ["sample_id", "convention", "location", "dates", "label", "label_2", "note"]
        + [f"{k}_{i + 1}" for i in range(postsPerPair) for k in ("post", "link")]
    )
    table = pd.DataFrame(rows)[columns]

    guide = pd.DataFrame({"How to label": [
        "One row = one user and one convention. Read the posts (the matched text is in 【】; open the link for images or the thread).",
        "label 1: at least one post refers to this convention (any year, any attitude: going, not going, badge, photos, travel, merch ...).",
        "label 0: none of the posts refers to it (another meaning of the letters, another event, a porn tag, a person's name ...).",
        "label ?: cannot tell, even with the link. Write why in note.",
        "label_2: leave empty, or a second person's label for the same rows (without looking at label), for agreement.",
        "Do not sort or delete rows, and do not change sample_id. Then run mentionPrecision(DATA_PATH)."
    ]})

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        table.to_excel(writer, sheet_name="label", index=False)
        guide.to_excel(writer, sheet_name="guide", index=False)
        sheet = writer.sheets["label"]
        widths = {"sample_id": 9, "convention": 22, "location": 18, "dates": 11, "label": 7, "label_2": 8, "note": 18}
        for j, column in enumerate(columns, start=1):
            letter = sheet.cell(row=1, column=j).column_letter
            sheet.column_dimensions[letter].width = widths.get(column, 60 if column.startswith("post") else 14)
            for i in range(2, len(table) + 2):
                sheet.cell(row=i, column=j).alignment = Alignment(wrap_text=True, vertical="top")
        for j in (5, 6):
            for i in range(1, len(table) + 2):
                sheet.cell(row=i, column=j).fill = PatternFill("solid", fgColor="FFF2CC")
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.freeze_panes = "E2"
        valid = DataValidation(type="list", formula1='"1,0,?"', allow_blank=True)
        sheet.add_data_validation(valid)
        valid.add(f"E2:F{len(table) + 1}")
        writer.sheets["guide"].column_dimensions["A"].width = 140

    return
