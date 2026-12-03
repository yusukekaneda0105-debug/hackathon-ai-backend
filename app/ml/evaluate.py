from collections import Counter, defaultdict
from statistics import median

import numpy as np
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import GroupKFold

from app.ml.models import (
    CLUSTER_COUNTS,
    cluster_assignment,
    cluster_candidate,
    cluster_model,
    cluster_silhouette,
    price_candidates,
    price_group_predictions,
    price_model,
    reference_data,
    rounded_prices,
    same_cluster_distances,
)


def median_baseline(train_rows, prices, targets):
    known_prices = defaultdict(list)
    for row, price in zip(train_rows, prices, strict=True):
        known_prices[row.category, row.condition].append(price)
    overall_median = median(prices)
    return [median(known_prices.get((row.category, row.condition), [overall_median])) for row in targets]


def report_prices(train_rows, train_prices, train_groups, rows, prices):
    train_values = np.asarray(train_rows, dtype=object)
    values = np.asarray(rows, dtype=object)
    for version, model in price_candidates().items():
        validation = price_group_predictions(model, train_values, train_prices, train_groups)
        model.fit(train_values, train_prices)
        predictions = rounded_prices(model.predict(values))
        print_price_metrics(version, train_prices, validation, prices, predictions)

    baseline_validation = np.empty(len(train_rows))
    for fit, validation in GroupKFold(4).split(train_values, groups=train_groups):
        baseline_validation[validation] = median_baseline(
            [train_rows[i] for i in fit],
            [train_prices[i] for i in fit],
            [train_rows[i] for i in validation],
        )
    baseline = median_baseline(train_rows, train_prices, rows)
    print_price_metrics("category/condition median", train_prices, baseline_validation, prices, baseline)

    model, margin, _, version = price_model()
    predictions = rounded_prices(model.predict(values))
    coverage = np.count_nonzero(np.abs(np.asarray(prices) - predictions) <= margin)
    print(f"Served price model: {version}, margin={margin} JPY, held-out coverage={coverage}/{len(prices)}")


def print_price_metrics(name, train_prices, validation, prices, predictions):
    print(
        f"{name}: group-CV MAE={mean_absolute_error(train_prices, validation):.1f}, "
        f"held-out MAE={mean_absolute_error(prices, predictions):.1f}, "
        f"held-out RMSE={root_mean_squared_error(prices, predictions):.1f} JPY"
    )


def report_clusters(train_rows, rows):
    train_values = np.asarray(train_rows, dtype=object)
    experiments = [("legacy", 4, False), *(("weighted", k, True) for k in CLUSTER_COUNTS)]
    for name, k, weighted in experiments:
        model = cluster_candidate(k, weighted=weighted).fit(train_values)
        results = []
        for split, split_rows in (("train", train_rows), ("held-out", rows)):
            vectors, labels = cluster_assignment(model, split_rows)
            score = cluster_silhouette(vectors, labels)
            displayed = f"{score:.3f}" if score is not None else "undefined"
            results.append(f"{split} silhouette={displayed}, sizes={sorted(Counter(labels).values())}")
        print(f"{name} k={k}: " + "; ".join(results))

    candidates = [row for row in train_rows if row.condition == "good"]
    targets = [row for row in rows if row.condition == "good"]
    legacy = cluster_candidate(4, weighted=False).fit(train_values)
    selected, _ = cluster_model()
    print(f"Served cluster model: weighted k={selected['clusters'].n_clusters}")
    for name, model in (("legacy", legacy), ("served", selected)):
        print(f"{name} examples (good condition; closest peer in cluster):")
        same_category = 0
        for target in targets:
            peers = same_cluster_distances(model, target, candidates)
            peer = candidates[min(peers, key=peers.get)] if peers else None
            if peer is not None and peer.category == target.category:
                same_category += 1
            description = f"{peer.title} [{peer.category}]" if peer else "no cluster peer"
            print(f"  {target.title} [{target.category}] -> {description}")
        print(f"  Same category at rank 1: {same_category}/{len(targets)}")


def main() -> None:
    train_rows, train_prices, train_groups = reference_data("train")
    rows, prices, groups = reference_data("evaluation")
    print(f"Train: {len(train_rows)} rows / {len(set(train_groups))} product families")
    print(f"Held-out: {len(rows)} rows / {len(set(groups))} product families")
    report_prices(train_rows, train_prices, train_groups, rows, prices)
    report_clusters(train_rows, rows)


if __name__ == "__main__":
    main()
