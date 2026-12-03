import csv
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from unicodedata import normalize

import numpy as np
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

REFERENCE_FILE = Path(__file__).with_name("reference_products.csv")
PRICE_MODEL_VERSION = "ridge-reference-v1"
CLUSTER_MODEL_VERSION = "kmeans-reference-v1"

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


def product_features(*, include_price: bool) -> ColumnTransformer:
    columns = [
        ("title", TfidfVectorizer(analyzer="char", ngram_range=(2, 3)), 0),
        ("category_brand_condition", OneHotEncoder(handle_unknown="ignore"), [1, 2, 3]),
    ]
    if include_price:
        price = Pipeline([("log", FunctionTransformer(log_prices)), ("scale", StandardScaler())])
        columns.append(("price", price, [4]))
    return ColumnTransformer(columns)


@lru_cache(maxsize=1)
def price_model() -> tuple[Pipeline, int, frozenset[str]]:
    rows, prices, groups = reference_data("train")
    features = np.asarray(rows, dtype=object)
    model = Pipeline([
        ("features", product_features(include_price=False)),
        ("regression", Ridge(alpha=1.0, solver="lsqr")),
    ])
    # Use training families only to estimate the typical size of a prediction error.
    predictions = cross_val_predict(model, features, prices, groups=groups, cv=GroupKFold(4))
    margin = int(np.ceil(np.quantile(np.abs(np.asarray(prices) - predictions), 0.90)))
    model.fit(features, prices)
    return model, margin, frozenset(row.category for row in rows)


@lru_cache(maxsize=1)
def cluster_model() -> tuple[Pipeline, frozenset[str]]:
    rows, _, _ = reference_data("train")
    model = Pipeline([
        ("features", product_features(include_price=True)),
        ("clusters", KMeans(n_clusters=4, random_state=42, n_init=10)),
    ])
    model.fit(np.asarray(rows, dtype=object))
    return model, frozenset(row.category for row in rows)
