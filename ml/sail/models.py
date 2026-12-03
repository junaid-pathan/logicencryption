"""
The two models from the paper plus the boost that combines them.

The paper only says "multichannel, multilayer neural network" without sizes, so the
layer sizes here are my own choice: one small MLP per output channel.
"""

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier

from locality import GATE_TYPES, SIZES, SNAPSHOT


"""random forest that says whether synthesis touched a locality"""
class ChangePredictor:
    def __init__(self, size: int = 6, seed: int = 0):
        self.size = size
        self.forest = RandomForestClassifier(n_estimators=100, random_state=seed)

    def fit(self, data: dict):
        self.forest.fit(data['x'][self.size], data['changed'])
        return self

    def predict(self, data: dict) -> np.ndarray:
        return self.forest.predict(data['x'][self.size]).astype(bool)


"""
channels for one locality size: a type classifier for each of the 3 snapshot gates
and one network for the links
"""
class ChannelNet:
    def __init__(self, seed: int = 0, max_iter: int = 150):
        def net():
            return MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=max_iter,
                                 batch_size=128, early_stopping=False,
                                 n_iter_no_change=10, random_state=seed)
        self.type_nets = [net() for _ in range(SNAPSHOT)]
        self.link_net = net()
        self.constant = {}

    def fit(self, x: np.ndarray, types: np.ndarray, links: np.ndarray):
        for slot, model in enumerate(self.type_nets):
            seen = np.unique(types[:, slot])
            if len(seen) == 1:      # nothing to learn, e.g. slot 0 is always XOR
                self.constant[slot] = seen[0]
            else:
                model.fit(x, types[:, slot])
        self.link_net.fit(x, links)
        return self

    """probabilities: types (N x 3 x num types), links (N x 6)"""
    def predict_proba(self, x: np.ndarray):
        types = np.zeros((len(x), SNAPSHOT, len(GATE_TYPES)))
        for slot, model in enumerate(self.type_nets):
            if slot in self.constant:
                types[:, slot, self.constant[slot]] = 1.0
            else:
                types[:, slot, model.classes_] = model.predict_proba(x)
        return types, self.link_net.predict_proba(x)


"""
one ChannelNet per locality size. they vote by adding up their confidences
"""
class ReconstructionEnsemble:
    def __init__(self, sizes=SIZES, seed: int = 0, max_iter: int = 150):
        self.nets = {size: ChannelNet(seed, max_iter) for size in sizes}

    def fit(self, data: dict):
        for size, net in self.nets.items():
            net.fit(data['x'][size], data['types'], data['links'])
        return self

    def predict(self, data: dict):
        votes = [net.predict_proba(data['x'][size]) for size, net in self.nets.items()]
        types = sum(v[0] for v in votes)
        links = sum(v[1] for v in votes) / len(votes)
        return types.argmax(axis=2), (links >= 0.5).astype(int)


"""if the change predictor says nothing happened, keep what we see"""
def boost(changed: np.ndarray, types: np.ndarray, links: np.ndarray, data: dict):
    types = np.where(changed[:, None], types, data['copy_types'])
    links = np.where(changed[:, None], links, data['copy_links'])
    return types, links
