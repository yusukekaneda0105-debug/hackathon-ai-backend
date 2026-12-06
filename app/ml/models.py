import csv
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from unicodedata import normalize

import numpy as np
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, silhouette_score
from sklearn.metrics.pairwise import euclidean_distances
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

REFERENCE_FILE = Path(__file__).with_name("reference_products.csv")
CLUSTER_MODEL_VERSION = "kmeans-weighted-reference-v2"
CLUSTER_COUNTS = (3, 4, 5)
CLUSTER_SCORE_TOLERANCE = 0.01
CLUSTER_WEIGHTS = {"title": 1.0, "category": 1.0, "brand_condition": 0.4, "price": 0.5}

CATEGORY_ALIASES = {
    "教科書": "教科書・参考書",
    "参考書": "教科書・参考書",
    "電卓": "電卓・文具",
    "文具": "電卓・文具",
}


class Listing(NamedTuple):
    title: str
    category: str
    brand: str
    condition: str
    price_yen: int | None


def normalized_text(value: str) -> str:
    return " ".join(normalize("NFKC", value).casefold().split())


def listing(
    title: str, category: str, brand: str | None, condition: str, price_yen: int | None = None
) -> Listing:
    category = normalized_text(category)
    return Listing(
        normalized_text(title),
        CATEGORY_ALIASES.get(category, category),
        normalized_text(brand or ""),
        condition,
        price_yen,
    )


def reference_data(split: str) -> tuple[list[Listing], list[int], list[int]]:
    rows, prices, groups = [], [], []
    with REFERENCE_FILE.open(encoding="utf-8", newline="") as source:
        for group, row in enumerate(csv.DictReader(source)):
            if row["split"] != split:
                continue
            for condition in ("like_new", "good", "fair"):
                price = int(row[condition])
                rows.append(listing(row["title"], row["category"], row["brand"], condition, price))
                prices.append(price)
                groups.append(group)
    return rows, prices, groups


def log_prices(values):
    return np.log1p(values.astype(float))


def title_features() -> TfidfVectorizer:
    return TfidfVectorizer(analyzer="char", ngram_range=(2, 3))


def price_candidates() -> dict[str, Pipeline]:
    estimators = {
        "ridge-reference-v1": Ridge(alpha=1.0, solver="lsqr"),
        "log-ridge-reference-v2": TransformedTargetRegressor(
            regressor=Ridge(alpha=1.0, solver="lsqr"),
            func=np.log1p,
            inverse_func=np.expm1,
        ),
    }
    return {
        version: Pipeline([
            ("features", ColumnTransformer([
                ("title", title_features(), 0),
                ("category_brand_condition", OneHotEncoder(handle_unknown="ignore"), [1, 2, 3]),
            ])),
            ("regression", estimator),
        ])
        for version, estimator in estimators.items()
    }


def rounded_prices(predictions):
    return np.maximum(1, np.rint(predictions))


def price_group_predictions(model, features, prices, groups):
    predictions = cross_val_predict(model, features, prices, groups=groups, cv=GroupKFold(4))
    return rounded_prices(predictions)


@lru_cache(maxsize=1)
def price_model() -> tuple[Pipeline, int, frozenset[str], str]:
    rows, prices, groups = reference_data("train")
    features = np.asarray(rows, dtype=object)
    candidates = price_candidates()
    validation = {
        version: price_group_predictions(model, features, prices, groups)
        for version, model in candidates.items()
    }
    # Choose the regressor and calibrate its range without reading the held-out families.
    version = min(validation, key=lambda name: mean_absolute_error(prices, validation[name]))
    predictions = validation[version]
    margin = int(np.ceil(np.quantile(np.abs(np.asarray(prices) - predictions), 0.90)))
    model = candidates[version]
    model.fit(features, prices)
    return model, margin, frozenset(row.category for row in rows), version


def cluster_candidate(n_clusters: int, *, weighted: bool) -> Pipeline:
    columns = [("title", title_features(), 0)]
    if weighted:
        columns.extend([
            ("category", OneHotEncoder(handle_unknown="ignore"), [1]),
            ("brand_condition", OneHotEncoder(handle_unknown="ignore"), [2, 3]),
        ])
    else:
        columns.append(("category_brand_condition", OneHotEncoder(handle_unknown="ignore"), [1, 2, 3]))
    price = Pipeline([("log", FunctionTransformer(log_prices)), ("scale", StandardScaler())])
    columns.append(("price", price, [4]))
    return Pipeline([
        ("features", ColumnTransformer(columns, transformer_weights=CLUSTER_WEIGHTS if weighted else None)),
        ("clusters", KMeans(n_clusters=n_clusters, random_state=42, n_init=10)),
    ])


def cluster_assignment(model: Pipeline, rows: list[Listing]):
    vectors = model["features"].transform(np.asarray(rows, dtype=object))
    return vectors, model["clusters"].predict(vectors)


def cluster_silhouette(vectors, labels) -> float | None:
    return float(silhouette_score(vectors, labels)) if 1 < len(set(labels)) < len(labels) else None


def same_cluster_distances(model: Pipeline, target: Listing, candidates: list[Listing]) -> dict[int, float]:
    vectors, labels = cluster_assignment(model, [target, *candidates])
    distances = euclidean_distances(vectors[:1], vectors[1:])[0]
    return {i: float(distance) for i, distance in enumerate(distances) if labels[i + 1] == labels[0]}


@lru_cache(maxsize=1)
def cluster_model() -> tuple[Pipeline, frozenset[str]]:
    rows, _, _ = reference_data("train")
    values = np.asarray(rows, dtype=object)
    scored = []
    for k in CLUSTER_COUNTS:
        candidate = cluster_candidate(k, weighted=True).fit(values)
        score = cluster_silhouette(*cluster_assignment(candidate, rows))
        if score is not None:
            scored.append((score, candidate))
    if not scored:
        raise ValueError("Training data did not form distinct clusters")
    best = max(score for score, _ in scored)
    # Prefer the smaller k when the training scores are nearly tied.
    model = next(candidate for score, candidate in scored if best - score <= CLUSTER_SCORE_TOLERANCE)
    return model, frozenset(row.category for row in rows)
