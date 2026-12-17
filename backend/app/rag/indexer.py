import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from app.config import CONFIG, DATA_DIR
from app.models.schemas import ClauseSnippet


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class OfficialClauseIndexer:
    """Indexes official government regulatory clauses with stable clause_ids for grounded RAG."""

    def __init__(self, clauses_path: Optional[Path] = None) -> None:
        path = clauses_path or (DATA_DIR / CONFIG.active_clauses_pack)
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        self.journey_id: str = payload.get("journey_id", "unknown")
        self.journey_name: str = payload.get("journey_name", "Unknown Journey")
        self.clauses: Dict[str, dict] = payload["clauses"]
        self._doc_tokens: Dict[str, Counter] = {}
        self._idf: Dict[str, float] = {}
        self._build_index()

    def _build_index(self) -> None:
        df: Counter = Counter()
        for cid, clause in self.clauses.items():
            full = f"{cid} {clause['title']} {clause['source']} {clause['summary']}"
            tokens = _tokenize(full)
            counts = Counter(tokens)
            self._doc_tokens[cid] = counts
            for tok in counts:
                df[tok] += 1
        total_docs = max(len(self.clauses), 1)
        self._idf = {
            tok: math.log((1 + total_docs) / (1 + freq)) + 1.0
            for tok, freq in df.items()
        }

    def get_by_ids(self, clause_ids: Iterable[str]) -> List[ClauseSnippet]:
        seen = set()
        results: List[ClauseSnippet] = []
        for cid in clause_ids:
            if cid in seen or cid not in self.clauses:
                continue
            seen.add(cid)
            c = self.clauses[cid]
            results.append(
                ClauseSnippet(
                    clause_id=cid,
                    title=c["title"],
                    source=c["source"],
                    summary=c["summary"],
                    score=1.0,
                )
            )
        return results

    def search(self, query: str, top_k: int = 3) -> List[ClauseSnippet]:
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        q_counts = Counter(q_tokens)
        scored: List[tuple[float, str]] = []
        for cid, d_counts in self._doc_tokens.items():
            score = 0.0
            for tok, qf in q_counts.items():
                if tok in d_counts:
                    score += qf * d_counts[tok] * self._idf.get(tok, 1.0)
            if score > 0:
                scored.append((round(score, 3), cid))
        scored.sort(reverse=True)
        out: List[ClauseSnippet] = []
        for score, cid in scored[:top_k]:
            c = self.clauses[cid]
            out.append(
                ClauseSnippet(
                    clause_id=cid,
                    title=c["title"],
                    source=c["source"],
                    summary=c["summary"],
                    score=score,
                )
            )
        return out
