"""TF-IDF + logistic regression categorizer (supervised ML baseline, Phase 2).

Two independent classifiers (category, control) share one feature configuration. Training
is deterministic and takes well under a second, so models are rebuilt from the versioned
corpus instead of committing pickled artifacts (unpickling untrusted files executes code).

Configuration options added after Phase 2 error analysis on the development split:
- `normalize`: replace slot-like tokens (ticket IDs, dates, quarters, numbers) with
  placeholders and drop stopwords except negations (SPURIOUS_SLOT_VALUE, STOPWORD_NOISE).
- `keyword_features`: append the keyword baseline's cue counts as features ("rules as
  features"); inherits the keyword vocabulary's authoring bias.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import FunctionTransformer

from complianceguard.ml.categories import (
    ControlLabel,
    EvidenceCategory,
    Prediction,
    TextEvidenceExample,
)
from complianceguard.ml.keyword_baseline import CONTROL_PATTERNS, GAP, IMPLEMENTED, IN_PROGRESS

MODEL_FAMILY = "tfidf-lr"
NEGATIONS = frozenset({"not", "no", "nor", "never", "none", "without", "cannot", "only"})
STOP_WORDS = sorted(ENGLISH_STOP_WORDS - NEGATIONS)
_SLOT_PATTERNS = (
    (re.compile(r"\b[a-z]{2,6}-\d{2,}\b"), " tkt "),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), " date "),
    (re.compile(r"\bq[1-4] \d{4}\b"), " quarter "),
    (re.compile(r"\b\d+(\.\d+)?%?"), " num "),
)
_CUE_PATTERNS = [IN_PROGRESS, GAP, IMPLEMENTED, *CONTROL_PATTERNS.values()]


def normalize_text(text: str) -> str:
    text = text.lower()
    for pattern, placeholder in _SLOT_PATTERNS:
        text = pattern.sub(placeholder, text)
    return text


def keyword_cues(texts) -> sparse.csr_matrix:
    rows = [[min(len(p.findall(t)), 3) / 3 for p in _CUE_PATTERNS] for t in texts]
    return sparse.csr_matrix(np.asarray(rows, dtype=float))


@dataclass(frozen=True)
class TfidfConfig:
    c: float = 1.0
    char_ngrams: bool = False
    normalize: bool = False
    keyword_features: bool = False

    @property
    def version(self) -> str:
        flags = "".join(
            f for f, on in (("+char", self.char_ngrams), ("+norm", self.normalize),
                            ("+kw", self.keyword_features)) if on
        )  # fmt: skip
        return f"{MODEL_FAMILY}(C={self.c}{flags})"


def build_pipeline(config: TfidfConfig) -> Pipeline:
    word = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        lowercase=True,
        preprocessor=normalize_text if config.normalize else None,
        stop_words=STOP_WORDS if config.normalize else None,
    )
    parts: list[tuple[str, object]] = [("word", word)]
    if config.char_ngrams:
        parts.append(
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True))
        )
    if config.keyword_features:
        parts.append(("cues", FunctionTransformer(keyword_cues, accept_sparse=True)))
    features = parts[0][1] if len(parts) == 1 else FeatureUnion(parts)
    return Pipeline(
        [
            ("features", features),
            (
                "clf",
                LogisticRegression(alpha=1.0 / config.c, max_iter=2000, class_weight="balanced"),
            ),
        ]
    )


class TfidfCategorizer:
    def __init__(self, config: TfidfConfig | None = None) -> None:
        self.config = config or TfidfConfig()
        self.name = self.config.version
        self._category = build_pipeline(self.config)
        self._control = build_pipeline(self.config)
        self._fitted = False

    def fit(self, examples: list[TextEvidenceExample]) -> TfidfCategorizer:
        texts = [e.text for e in examples]
        self._category.fit(texts, [e.category.value for e in examples])
        self._control.fit(texts, [e.control.value for e in examples])
        self._fitted = True
        return self

    def predict(self, texts: list[str]) -> list[Prediction]:
        if not self._fitted:
            raise RuntimeError("categorizer is not fitted")
        cat_proba = self._category.predict_proba(texts)
        ctl_proba = self._control.predict_proba(texts)
        cat_labels = self._category.classes_
        ctl_labels = self._control.classes_
        out = []
        for cp, kp in zip(cat_proba, ctl_proba, strict=True):
            ci, ki = int(np.argmax(cp)), int(np.argmax(kp))
            out.append(
                Prediction(
                    category=EvidenceCategory(cat_labels[ci]),
                    control=ControlLabel(ctl_labels[ki]),
                    category_confidence=float(cp[ci]),
                    control_confidence=float(kp[ki]),
                )
            )
        return out
