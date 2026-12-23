"""Train the small network that knows what people in the Story are like, on the practice people of story_lives.py.

A person is a short list of sentences: their background, their Dao, and what happened to them, the oldest first. A GRU
reads their meanings in order and says how much this person takes, yields, goes around or refuses, for three kinds of
pressure. It is taught at two moments: after the older years, and after the last days. What everybody is like on average
is kept apart, so that the game can turn it down.

    python tools/story_mind.py FOLDER            train, test on people it never saw, write story/mind.json and story/years.jsonl

Needs torch. The meanings come from the embedding server the Factory already uses and are kept in FOLDER/meanings.npz.
"""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import urllib.request

import numpy as np
import torch
from torch import nn

from story_lives import lines, way

SERVER = "http://127.0.0.1:11448/v1/embeddings"
SIZE, WIDTH = 768, 32
PRESSED, WAYS = 3, 4


def meanings(folder: Path, texts: list[str]) -> dict[str, np.ndarray]:
    file = folder / "meanings.npz"
    known = {}
    if file.exists():
        with np.load(file, allow_pickle=False) as kept:
            known = dict(zip(kept["texts"].tolist(), kept["vectors"]))
    missing = [text for text in dict.fromkeys(texts) if text not in known]
    for at in range(0, len(missing), 16):
        some = missing[at:at + 16]
        body = json.dumps({"input": [f"title: none | text: {text}" for text in some]}).encode()
        with urllib.request.urlopen(urllib.request.Request(SERVER, body, {"Content-Type": "application/json"}), timeout=120) as answer:
            for text, row in zip(some, sorted(json.load(answer)["data"], key=lambda row: row["index"])):
                vector = np.array(row["embedding"], dtype=np.float32)
                known[text] = vector / np.linalg.norm(vector)
        if at % 512 == 0 or at + 16 >= len(missing):
            np.savez(file, texts=np.array(list(known)), vectors=np.stack(list(known.values())))
    return known


class Mind(nn.Module):
    def __init__(self):
        super().__init__()
        self.hear = nn.Linear(SIZE, WIDTH)
        self.live = nn.GRU(WIDTH, WIDTH, batch_first=True)
        self.like = nn.Linear(WIDTH, PRESSED * WAYS, bias=False)
        self.loose = nn.Dropout(.5)  # a few hundred people are soon learned by heart
        with torch.no_grad():
            self.hear.weight *= 10  # a meaning is one unit long over 768 numbers, too faint to start from

    def forward(self, told, when):
        """People x sentences x SIZE and the two moments in; how they differ from everybody out: people x 2 x PRESSED x WAYS."""
        out, _ = self.live(torch.tanh(self.hear(self.loose(told))))
        return self.like(self.loose(out[torch.arange(len(out))[:, None], when])).unflatten(-1, (PRESSED, WAYS))


def loss(scores, like):
    return -(like * scores.log_softmax(-1)).sum(-1).mean()


def train(told, when, like, watched: int, seed: int = 1) -> tuple[Mind, torch.Tensor]:
    """The network, and what everybody is like. ``watched`` people tell when to stop."""
    torch.manual_seed(seed)
    order = torch.randperm(len(told))
    held, fit = order[:watched], order[watched:]
    everybody = like[fit].mean((0, 1)).log()
    mind, best, left = Mind(), (9e9, None), 15
    steps = torch.optim.AdamW(mind.parameters(), lr=2e-3, weight_decay=.3)
    for _ in range(200):
        mind.train()
        for some in fit[torch.randperm(len(fit))].split(16):
            steps.zero_grad()
            loss(everybody + mind(told[some], when[some]), like[some]).backward()
            steps.step()
        mind.eval()
        with torch.no_grad():
            now = loss(everybody + mind(told[held], when[held]), like[held]).item()
        if now < best[0]:
            best, left = (now, {key: value.clone() for key, value in mind.state_dict().items()}), 15
        elif not (left := left - 1):
            break
    mind.load_state_dict(best[1])
    return mind.eval(), everybody


def main(folder: Path) -> None:
    torch.set_num_threads(2)
    people = lines(folder / "people.jsonl")
    raised = {back["name"]: back["text"] for back in json.loads((folder / "pool.json").read_text())["backgrounds"]}
    for one in people:
        one["told"][0] = raised[one["back"]]  # without the age, so that the game can keep what the network takes in from it
    known = meanings(folder, [text for one in people for text in one["told"]])
    told = torch.zeros(len(people), max(len(one["told"]) for one in people), SIZE)
    for at, one in enumerate(people):
        told[at, :len(one["told"])] = torch.from_numpy(np.stack([known[text] for text in one["told"]]))
    when = torch.tensor([[one["older"] - 1, len(one["told"]) - 1] for one in people])
    like = torch.tensor([one["temper"] for one in people]).clamp_min(1e-3)
    like = like / like.sum(-1, keepdim=True)

    scores, hits = {}, {}
    parts = 6
    for part, (group, new) in enumerate((group, new) for group in ("dao", "back") for new in range(parts)):  # each Dao and each background is new once
        names = sorted({one[group] for one in people})
        random.Random(3).shuffle(names)
        away = torch.tensor([one[group] in names[new::parts] for one in people])
        mind, everybody = train(told[~away], when[~away], like[~away], max(4, int((~away).sum()) // 8))
        with torch.no_grad():
            own = mind(told[away], when[away])
        real = like[away]
        swap = torch.randperm(len(own), generator=torch.Generator().manual_seed(2))
        for name, guess in {"everybody is the same": torch.zeros_like(own), "somebody else's life": own[swap], "this person before the last days": own[:, :1].expand_as(own), "this person now": own}.items():
            scores.setdefault((group, name), []).append((loss(everybody + guess, real).item(), int(away.sum())))
            hits.setdefault((group, name), []).append((((everybody + guess).argmax(-1) == real.argmax(-1)).float().mean().item(), int(away.sum())))
        scores.setdefault((group, "a perfect copy"), []).append((-(real * real.log()).sum(-1).mean().item(), int(away.sum())))
    mean = lambda some: sum(one * count for one, count in some) / sum(count for _, count in some)
    print(f"{len(people)} people. Lower is closer to the big model's own reading; 'hits' is how often the strongest way is the same.")
    for (group, name), some in scores.items():
        print(f"  people with a new {'Dao' if group == 'dao' else 'background'}: {name:32s} {mean(some):.3f}" + (f"  hits {mean(hits[group, name]):.0%}" if (group, name) in hits else ""))

    ship(folder, *train(told, when, like, max(4, len(people) // 8)))


def ship(folder: Path, mind: Mind, everybody: torch.Tensor) -> None:
    """The network for the game, with what it takes in from every background, Dao and life event, so that the game need not read them again."""
    short = lambda value, places=5: [short(one, places) for one in value] if isinstance(value, list) else round(value, places)
    story, pool = Path(__file__).resolve().parents[1] / "story", json.loads((folder / "pool.json").read_text())
    years = lines(folder / "years.jsonl")
    known = meanings(folder, [*(back["text"] for back in pool["backgrounds"]), *(way(dao, wrong) for dao in pool["daos"] for wrong in (False, True)),
                              *(f"{year['when']} {met}" for year in years for met in year["met"])])

    def heard(texts: list[str]) -> list:
        with torch.no_grad():
            return short(torch.tanh(mind.hear(torch.from_numpy(np.stack([known[text] for text in texts])))).tolist(), 3)

    (story / "mind.json").write_text(json.dumps({
        "everybody": short(everybody.tolist()), **{key: short(value.tolist()) for key, value in mind.state_dict().items()},
        "raised": {back["name"]: {"means": short(known[back["text"]].tolist(), 3), "heard": heard([back["text"]])[0]} for back in pool["backgrounds"]},
        "daos": {dao["name"]: heard([way(dao, False), way(dao, True)]) for dao in pool["daos"]}}))
    with (story / "years.jsonl").open("w") as out:
        for year in years:
            out.write(json.dumps({**year, "heard": heard([f"{year['when']} {met}" for met in year["met"]])}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
