from typing import Protocol


class Executor(Protocol):
    def submit(self, workflow: object) -> str:
        """Submit a resolved workflow and return a job ID; contract not finalized."""
        ...
