from __future__ import annotations
from abc import ABC, abstractmethod

from .schemas import EvidenceItem, RabItem, RuleResult, CriterionSpec


class RetrievalAdapter(ABC):
    @abstractmethod
    def search_tor(self, query: str, review_id: str, top_k: int = 5) -> list[EvidenceItem]:
        ...

    @abstractmethod
    def search_reference(self, query: str, top_k: int = 6) -> list[EvidenceItem]:
        ...

    def search_rab(self, query: str, top_k: int = 4) -> list[EvidenceItem]:
        """Optional RAB channel. Criteria that require RAB evidence use it."""
        return []


class DatabaseAdapter(ABC):
    @abstractmethod
    def get_checklist(self, screening: str) -> list[CriterionSpec]:
        ...

    @abstractmethod
    def get_rab_items(self, review_id: str) -> list[RabItem]:
        ...

    @abstractmethod
    def get_rule_results(self, review_id: str) -> list[RuleResult]:
        ...


class StubRetrievalAdapter(RetrievalAdapter):
    def __init__(self, tor_results: list[EvidenceItem] | None = None,
                 reference_results: list[EvidenceItem] | None = None):
        self._tor = tor_results or []
        self._ref = reference_results or []

    def search_tor(self, query: str, review_id: str, top_k: int = 5) -> list[EvidenceItem]:
        return self._tor[:top_k]

    def search_reference(self, query: str, top_k: int = 6) -> list[EvidenceItem]:
        return self._ref[:top_k]

    def search_rab(self, query: str, top_k: int = 4) -> list[EvidenceItem]:
        return []


class StubDatabaseAdapter(DatabaseAdapter):
    def __init__(self, checklist: list[CriterionSpec] | None = None,
                 rab_items: list[RabItem] | None = None,
                 rule_results: list[RuleResult] | None = None):
        self._checklist = checklist or []
        self._rab = rab_items or []
        self._rules = rule_results or []

    def get_checklist(self, screening: str) -> list[CriterionSpec]:
        return self._checklist

    def get_rab_items(self, review_id: str) -> list[RabItem]:
        return self._rab

    def get_rule_results(self, review_id: str) -> list[RuleResult]:
        return self._rules
