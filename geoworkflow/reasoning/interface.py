from typing import Protocol

from geoworkflow.contracts.problem import StructuredProblem


class Reasoner(Protocol):
    def solve(self, problem: StructuredProblem) -> object:
        """Solve a validated problem. Result contract will be designed separately."""
        ...
