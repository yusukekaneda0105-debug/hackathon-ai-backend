from collections import Counter, defaultdict
from statistics import median

import numpy as np
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, silhouette_score

from app.ml.models import cluster_model, price_model, reference_data


def main() -> None:
    train_rows, train_prices, train_groups = reference_data("train")
    rows, prices, groups = reference_data("evaluation")
    values = np.asarray(rows, dtype=object)
    print(f"Train: {len(train_rows)} rows / {len(set(train_groups))} product families")
    print(f"Evaluation: {len(rows)} rows / {len(set(groups))} product families")

    regression, margin, _ = price_model()
    predictions = np.maximum(1, np.rint(regression.predict(values)))
    baseline_prices = defaultdict(list)
    for row, price in zip(train_rows, train_prices, strict=True):
        baseline_prices[row.category, row.condition].append(price)
    overall_median = median(train_prices)
    baseline = [
        median(baseline_prices.get((row.category, row.condition), [overall_median])) for row in rows
    ]
    print(f"Price MAE (JPY): {mean_absolute_error(prices, predictions):.1f}")
    print(f"Price RMSE (JPY): {root_mean_squared_error(prices, predictions):.1f}")
    print(f"Category/condition median baseline MAE (JPY): {mean_absolute_error(prices, baseline):.1f}")
    print(f"Price range half-width (JPY): {margin}")
    print(f"Evaluation prices inside range: {int(np.sum(np.abs(prices - predictions) <= margin))}/{len(prices)}")

    clustering, _ = cluster_model()
    for split, split_rows in (("train", train_rows), ("evaluation", rows)):
        vectors = clustering["features"].transform(np.asarray(split_rows, dtype=object))
        labels = clustering["clusters"].predict(vectors)
        sizes = dict(sorted(Counter(int(label) for label in labels).items()))
        score = (
            f"{silhouette_score(vectors, labels):.3f}"
            if 1 < len(sizes) < len(split_rows) else "undefined"
        )
        print(f"Clustering {split}: silhouette={score}, cluster sizes={sizes}")


if __name__ == "__main__":
    main()
