"""Compare a small GRU with popularity on local MerRec preview pages."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import torch
from torch import nn
from torch.nn.utils.rnn import pad_sequence

PREVIEW_ROWS = 1000
CATEGORY = "Women"
CUTOFF = datetime(2023, 5, 29)
TOP_K = 10


def load_sessions(pages: list[Path]) -> list[list[tuple[datetime, int]]]:
    sessions = defaultdict(list)
    row_ids = set()
    for path in pages:
        for entry in json.loads(path.read_text())["rows"]:
            row_index = entry["row_idx"]
            if row_index in row_ids:
                raise ValueError(f"Repeated preview row index: {row_index}")
            row_ids.add(row_index)
            row = entry["row"]
            if row["event_id"] == "item_view" and row["c0_name"] == CATEGORY:
                sessions[row["session_id"]].append(
                    (datetime.fromisoformat(row["stime"]), row_index, row["item_id"])
                )
    if row_ids != set(range(PREVIEW_ROWS)):
        raise ValueError(f"Expected the first {PREVIEW_ROWS} preview rows")
    return [[(time, item) for time, _, item in sorted(rows)] for rows in sessions.values()]


class NextViewModel(nn.Module):
    def __init__(self, catalog_size: int):
        super().__init__()
        self.embedding = nn.Embedding(catalog_size + 1, 32, padding_idx=0)
        self.gru = nn.GRU(32, 32, batch_first=True)
        self.scores = nn.Linear(32, catalog_size + 1)

    def forward(self, items: torch.Tensor) -> torch.Tensor:
        states, _ = self.gru(self.embedding(items))
        return self.scores(states)


def run(sessions: list[list[tuple[datetime, int]]]) -> None:
    train = [s for s in sessions if s[-1][0] < CUTOFF]
    evaluation = [s for s in sessions if s[0][0] >= CUTOFF]
    train_items = Counter(item for session in train for _, item in session)
    multi_view_train = [s for s in train if len(s) >= 2]
    multi_view_evaluation = [s for s in evaluation if len(s) >= 2]
    if not (multi_view_train and multi_view_evaluation):
        raise ValueError("Both time splits need sessions with at least two views")
    vocab = {item: index for index, item in enumerate(sorted(train_items), start=1)}
    popular = {item for item, _ in sorted(train_items.items(), key=lambda row: (-row[1], row[0]))[:TOP_K]}

    def encode(session):
        return torch.tensor([vocab.get(item, 0) for _, item in session], dtype=torch.long)

    sequences = [encode(s) for s in multi_view_train]
    inputs = pad_sequence([seq[:-1] for seq in sequences], batch_first=True)
    labels = pad_sequence([seq[1:] for seq in sequences], batch_first=True)
    torch.manual_seed(42)
    torch.set_num_threads(1)
    model = NextViewModel(len(vocab))
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
    loss_fn = nn.CrossEntropyLoss(ignore_index=0)

    for _ in range(20):
        optimizer.zero_grad()
        scores = model(inputs)
        loss = loss_fn(scores.flatten(0, 1), labels.flatten())
        loss.backward()
        optimizer.step()

    model.eval()
    hits = popular_hits = targets = known_targets = 0
    with torch.inference_mode():
        for session in multi_view_evaluation:
            # Each unidirectional output sees only the prefix ending at that position.
            scores = model(encode(session)[:-1].unsqueeze(0))[0, :, 1:]
            top_indices = scores.topk(min(TOP_K, len(vocab)), dim=-1).indices + 1
            for (_, item), top in zip(session[1:], top_indices, strict=True):
                index = vocab.get(item, 0)
                known_targets += int(index != 0)
                hits += int(index in top.tolist())
                popular_hits += int(item in popular)
                targets += 1

    print(f"rows={PREVIEW_ROWS} category={CATEGORY} views={sum(map(len, sessions))} cutoff={CUTOFF.isoformat()}")
    print(f"training_sessions={len(train)} multi_view={len(multi_view_train)} evaluation_sessions={len(evaluation)} "
          f"multi_view={len(multi_view_evaluation)} crossing_cutoff={len(sessions) - len(train) - len(evaluation)}")
    print(f"candidate_items={len(vocab)} held_out_targets={targets} known_targets={known_targets}")
    print(f"HitRate@{TOP_K}: GRU={hits}/{targets} ({hits / targets:.2%}); "
          f"popularity={popular_hits}/{targets} ({popular_hits / targets:.2%})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, nargs="+", help="Local Hugging Face datasets-server rows JSON pages")
    run(load_sessions(parser.parse_args().pages))
