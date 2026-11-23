"""Non-queuing read run admission for one event loop."""


class RunLease:
    def __init__(self, admission: "RunAdmission") -> None:
        self._admission = admission

    def release(self) -> None:
        if self._admission is not None:
            self._admission._in_use -= 1
            self._admission = None


class RunAdmission:
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("Run capacity must be positive.")
        self.capacity = capacity
        self._in_use = 0
        self.closed = False

    @property
    def in_use(self) -> int:
        return self._in_use

    def try_acquire(self) -> RunLease | None:
        if self.closed or self._in_use >= self.capacity:
            return None
        self._in_use += 1
        return RunLease(self)

    def close(self) -> None:
        self.closed = True
