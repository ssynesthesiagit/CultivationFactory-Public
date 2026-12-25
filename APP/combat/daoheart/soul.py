"""The trained network: one stream of feeling per fighter that lives through the whole fight. Its numbers are in heart.npz."""
import numpy as np


def _silu(x): return x / (1 + np.exp(-np.clip(x, -60, 60)))
def _sig(x): return 1 / (1 + np.exp(-np.clip(x, -60, 60)))
def _soft(x): e = np.exp(x - x.max(0)); return e / e.sum(0)


class Soul:
    def __init__(s, path):
        with np.load(path) as d: s.w = {k: d[k].astype(np.float32) for k in d.files}
        s.H, s.kept = int(s.w["cfg_H"]), int(s.w["cfg_mem"])  # the size of a stream, and of what stays of it

    def lin(s, n, x): y = x @ s.w[n + ".weight"].T; b = s.w.get(n + ".bias"); return y if b is None else y + b
    def ln(s, n, x): m = x.mean(-1, keepdims=True); return (x - m) / np.sqrt(((x - m) ** 2).mean(-1, keepdims=True) + 1e-5) * s.w[n + ".weight"] + s.w[n + ".bias"]

    def mlp(s, n, x):
        for i in (0, 3): x = _silu(s.ln(f"{n}.{i + 1}", s.lin(f"{n}.{i}", x)))
        return x

    def sleep(s, h, kept): return np.tanh(s.lin("rest", h) + s.lin("old", kept))  # after a fight: what stays of the stream
    def wake(s, kept): return np.tanh(s.lin("rise", kept))  # before the next one: where it begins

    def think(s, o, h, friends):
        """o = lens.view(...), h = this fighter's stream, friends = the streams of up to two friends, who are heard. Returns (a number for every move, the new stream)."""
        w, me = s.mlp("token", o["who"][o["there"]]), s.mlp("self_", np.concatenate([o["me"], o["dao"]]))
        if o["past"].any(): w = w + s.lin("bond.2", np.tanh(s.lin("bond.0", o["past"][o["there"]])))
        W4 = w.reshape(len(w), 4, -1)
        att = _soft((W4 * s.lin("ask", me).reshape(4, -1)).sum(-1) / 8 + s.lin("near", w)); pooled = (W4 * att[..., None]).sum(0).reshape(-1)
        c = s.lin("join", np.concatenate([s.mlp("move", o["cand"]), w[o["target"]]], -1))
        x = _silu(s.ln("into.1", s.lin("into.0", np.concatenate([me, pooled, c.max(0), c.mean(0)]))))
        if friends: x = x + s.lin("hear", np.tanh(s.lin("say", np.stack(friends))).sum(0))
        a, b, H = x @ s.w["gru.weight_ih"].T + s.w["gru.bias_ih"], h @ s.w["gru.weight_hh"].T + s.w["gru.bias_hh"], s.H
        r, z = _sig(a[:H] + b[:H]), _sig(a[H:2 * H] + b[H:2 * H]); h = (1 - z) * np.tanh(a[2 * H:] + r * b[2 * H:]) + z * h
        q = np.broadcast_to(s.mlp("want", np.concatenate([h, me, o["dao"]])), c.shape)
        return s.lin("score.2", _silu(s.lin("score.0", np.concatenate([c, q, c * q], -1))))[:, 0] + s.w["trust"] * o["prior"], h
