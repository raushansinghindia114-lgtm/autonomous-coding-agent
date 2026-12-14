from threading import Lock, Event


class OutputBuffer:

    def __init__(self, max_bytes: int = 65536):

        if max_bytes <= 0:
            raise ValueError("Output limit must be positive")

        self.max_bytes = max_bytes

        self.stdout = bytearray()
        self.stderr = bytearray()

        self.lock = Lock()
        self.limit_exceeded = Event()

    def append(self, data: bytes, stream: str):

        with self.lock:

            remaining = self.max_bytes - (
                len(self.stdout) + len(self.stderr)
            )

            target = (
                self.stdout if stream == "stdout"
                else self.stderr
            )

            target.extend(data[:remaining])

            if len(data) > remaining:
                self.limit_exceeded.set()

    def get_output(self) -> tuple[str, str]:

        with self.lock:

            return (
                self.stdout.decode("utf-8", errors="replace"),
                self.stderr.decode("utf-8", errors="replace")
            )