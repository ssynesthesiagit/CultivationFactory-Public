"""Train the small network that knows the people of the Story: who somebody is, what they do and what comes back to them.

It reads a person once, background, Dao and what has happened to them, the oldest first, and keeps who they are as a few numbers. From these, whoever stands
there and what they feel for them, one part says how much they take, yield, go around or refuse. Another says, shown what is going on and all that they
remember, which of it comes back to them. It learns this from the moments of story_moments.py.

    python tools/story_mind.py FOLDER            train, test on people, scenes and memories it never saw, write story/mind.npz

Needs torch. The meanings come from the embedding server the Factory already uses and are kept in FOLDER/meanings.npz.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import urllib.request

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

from story_lives import lines, way

SERVER = "http://127.0.0.1:8188/v1/embeddings"
RECORD, PASSAGE = "title: none | text: ", "task: search result | query: "  # the game reads what has happened as the one, and what is going on as the other
SIZE, WIDTH, ROOM = 768, 32, 24
KINDS = ("stronger", "weaker", "asking", "even")  # who stands before them; the game knows the first three
WAYS = 4


def meanings(folder: Path, texts: list[str]) -> dict[str, np.ndarray]:
    file, known = folder / "meanings.npz", {}
    if file.exists():
        with np.load(file) as kept:
            known = dict(zip(kept["texts"].tolist(), kept["vectors"]))
    missing = [text for text in dict.fromkeys(texts) if text not in known]
    for at in range(0, len(missing), 16):
        some = missing[at:at + 16]
        with urllib.request.urlopen(urllib.request.Request(SERVER, json.dumps({"input": some}).encode(), {"Content-Type": "application/json"}), timeout=120) as answer:
            for text, row in zip(some, sorted(json.load(answer)["data"], key=lambda row: row["index"])):
                vector = np.array(row["embedding"], dtype=np.float32)
                known[text] = vector / np.linalg.norm(vector)
    if missing:
        np.savez(file, texts=np.array(list(known)), vectors=np.stack(list(known.values())))
    return known


class Mind(nn.Module):
    def __init__(self):
        super().__init__()
        self.hear, self.live = nn.Linear(SIZE, WIDTH), nn.GRU(WIDTH, WIDTH, batch_first=True)
        self.think, self.like = nn.Linear(WIDTH + 2 + len(KINDS), 2 * WIDTH), nn.Linear(2 * WIDTH, WAYS, bias=False)
        self.everybody = nn.Parameter(torch.zeros(len(KINDS), WAYS))
        self.ask, self.key = nn.Linear(2 * WIDTH, WIDTH), nn.Linear(WIDTH, WIDTH)
        self.hint = nn.Parameter(torch.zeros(3))  # what else tells whether something comes back: how long ago it was, the same person, how much they are loved or hated
        self.loose, self.looser = nn.Dropout(.2), nn.Dropout(.4)
        with torch.no_grad():
            self.hear.weight *= 10  # a meaning is one unit long over 768 numbers, too faint to start from

    def heard(self, meaning): return torch.tanh(self.hear(self.looser(meaning.float())))

    def forward(self, some, which):
        """The scores of every way and of every memory for these moments."""
        who, bond, kind, same = some["who"][which], some["bond"][which][:, None], some["kind"][which], some["same"][which]
        out, _ = self.live(self.heard(some["told"][who]))
        being = out[torch.arange(len(who)), some["count"][who] - 1]
        way = self.everybody[kind] + self.like(self.loose(torch.tanh(self.think(torch.cat([self.loose(being), bond, bond.abs(), F.one_hot(kind, len(KINDS)).float()], -1)))))
        ask = self.ask(self.loose(torch.cat([self.heard(some["scene"][which]), being], -1)))
        back = torch.einsum("bi,bri->br", ask, self.key(self.heard(some["life"][which]))) / WIDTH ** .5 + self.hint[0] * some["days"][which] + self.hint[1] * same + self.hint[2] * same * bond.abs()
        return {"way": way, "back": back.masked_fill(~some["there"][which], -1e9)}


def table(people: list[dict], raised: dict[str, str], folder: Path, device: str) -> dict[str, torch.Tensor]:
    for one in people:
        one["told"][0] = raised[one["back"]]  # without the age, so that the game can keep what the network takes in from it
    rows = [(who, moment) for who, one in enumerate(people) for moment in one["moments"]]
    known = meanings(folder, [text for who, one in enumerate(people) for text in (*(RECORD + text for text in one["told"]), *(PASSAGE + moment["scene"] for moment in one["moments"]), *(RECORD + memory["text"] for moment in one["moments"] for memory in moment["memories"]))])
    some = {"told": torch.zeros(len(people), max(len(one["told"]) for one in people), SIZE, dtype=torch.half), "count": torch.tensor([len(one["told"]) for one in people]),
            "who": torch.tensor([who for who, _ in rows]), "scene": torch.zeros(len(rows), SIZE, dtype=torch.half), "life": torch.zeros(len(rows), ROOM, SIZE, dtype=torch.half), "there": torch.zeros(len(rows), ROOM, dtype=torch.bool),
            "days": torch.zeros(len(rows), ROOM), "same": torch.zeros(len(rows), ROOM), "back": torch.zeros(len(rows), ROOM), "bond": torch.tensor([moment["bond"] / 10 for _, moment in rows]),
            "kind": torch.tensor([KINDS.index(moment["kind"]) for _, moment in rows]), "way": torch.tensor([moment["way"] for _, moment in rows])}
    for who, one in enumerate(people):
        some["told"][who, :len(one["told"])] = torch.from_numpy(np.stack([known[RECORD + text] for text in one["told"]]))
    for row, (_, moment) in enumerate(rows):
        some["scene"][row] = torch.from_numpy(known[PASSAGE + moment["scene"]])
        for at, memory in enumerate(moment["memories"]):
            some["life"][row, at], some["there"][row, at], some["back"][row, at] = torch.from_numpy(known[RECORD + memory["text"]]), True, moment["mind"][at]
            some["days"][row, at], some["same"][row, at] = math.log1p(memory["days"]) / 8, memory["who"] == moment["who"]
    return {key: value.to(device) for key, value in some.items()}


def off(scores, like):
    """How far the network is from the big model's answer (0 = the same). Where that was "nothing", it does not count."""
    return (like * (like.clamp_min(1e-6).log() - scores.log_softmax(-1))).sum(-1)


@torch.no_grad()
def says(mind: Mind, some, which) -> dict[str, torch.Tensor]:
    mind.eval()
    parts = [mind(some, at) for at in which.split(256)]
    return {key: torch.cat([part[key] for part in parts]) for key in parts[0]}


def train(some, seed: int = 1) -> Mind:
    """A tenth of the people tell when to stop."""
    torch.manual_seed(seed)
    device, held = some["who"].device, len(some["count"]) // 10
    every = torch.arange(len(some["who"]), device=device)
    watched, fit = every[some["who"] < held], every[some["who"] >= held]
    mind, best, left = Mind().to(device), (9e9, None), 12
    steps = torch.optim.AdamW(mind.parameters(), lr=1.5e-3, weight_decay=.05)
    while left:
        mind.train()
        for which in fit[torch.randperm(len(fit), device=device)].split(192):
            steps.zero_grad()
            sum(off(value, some[key][which]).mean() for key, value in mind(some, which).items()).backward()
            nn.utils.clip_grad_norm_(mind.parameters(), 1.)
            steps.step()
        now = sum(off(value, some[key][watched]).mean().item() for key, value in says(mind, some, watched).items())
        best, left = ((now, {key: value.clone() for key, value in mind.state_dict().items()}), 12) if now < best[0] - 1e-4 else (best, left - 1)
    mind.load_state_dict(best[1])
    return mind.eval()


def test(mind: Mind, some) -> None:
    """How often the network says what the big model said, next to plainer ways."""
    every = torch.arange(len(some["who"]), device=some["who"].device)
    said, newest = says(mind, some, every), some["there"].sum(1) - 1
    share = lambda hit: f"{hit.mean():6.1%} (+-{hit.std() / len(hit) ** .5:.1%})"

    def shown(scores):
        """The big model's choice is among the two best and the newest, which is what the game master sees."""
        two = scores.scatter(1, newest[:, None], -1e9).masked_fill(~some["there"], -1e9).topk(2, 1).indices
        return some["back"].gather(1, torch.cat([two, newest[:, None]], 1)).sum(1)

    print(f"{len(every)} moments with new people, scenes and memories, {some['there'].sum(1).float().mean():.0f} memories each. How often it is what the big model said:")
    print("  what comes back to them, among the three that the game master sees:", share(shown(said["back"])))
    print("    the two whose words are closest and the newest                  ", share(shown(torch.einsum("bri,bi->br", some["life"].float(), some["scene"].float()))))
    print("    the newest three                                                ", share(shown(torch.arange(ROOM, device=every.device).float().expand(len(every), -1))))
    print(f"  what they do: {share(some['way'].gather(1, said['way'].argmax(1, keepdim=True))[:, 0])}, always the same {some['way'].mean(0).max():.1%}")


def ship(mind: Mind, folder: Path, pool: dict) -> None:
    """The network for the game, with what it takes in from every background, Dao and life event, so that the game need not read them again."""
    years = lines(Path(__file__).resolve().parents[1] / "story" / "years.jsonl")
    known = meanings(folder, [RECORD + text for text in (*(back["text"] for back in pool["backgrounds"]), *(way(dao, wrong) for dao in pool["daos"] for wrong in (False, True)), *(f"{year['when']} {met}" for year in years for met in year["met"]))])
    read = lambda texts: np.stack([known[RECORD + text] for text in texts])
    with torch.no_grad():
        heard = lambda texts: torch.tanh(mind.cpu().hear(torch.from_numpy(read(texts)))).numpy()
        raised = [back["text"] for back in pool["backgrounds"]]
        kept = {**{key: value.numpy() for key, value in mind.cpu().state_dict().items()}, "raised.means": read(raised), "raised.heard": heard(raised),
                "daos.heard": np.stack([heard([way(dao, False), way(dao, True)]) for dao in pool["daos"]]), "years.heard": np.stack([heard([f"{year['when']} {met}" for met in year["met"]]) for year in years])}
    np.savez_compressed(Path(__file__).resolve().parents[1] / "story" / "mind.npz", raised=np.array([back["name"] for back in pool["backgrounds"]]), daos=np.array([dao["name"] for dao in pool["daos"]]),
                        **{key: value.astype(np.float16) for key, value in kept.items()})


def main() -> None:
    global SERVER
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--server", default=SERVER)
    given = parser.parse_args()
    SERVER = given.server
    torch.set_num_threads(2)
    device, pool = "cuda" if torch.cuda.is_available() else "cpu", json.loads((given.folder / "pool.json").read_text())
    raised = {back["name"]: back["text"] for back in pool["backgrounds"]}
    people = lines(given.folder / "moments.jsonl")
    random.Random(3).shuffle(people)
    mind = train(table(people, raised, given.folder, device))
    for file in ("test.jsonl", "few.jsonl"):
        test(mind, table(lines(given.folder / file), raised, given.folder, device))
    ship(mind, given.folder, pool)


if __name__ == "__main__":
    main()
