class JobNotFound(Exception):
    pass


class JobConflict(Exception):
    pass


class QueueFull(Exception):
    pass


class ReviewError(ValueError):
    """An approval error with a message safe to display in the CLI."""


class InvalidGeneratedCode(ValueError):

    def __init__(self, code: str, error: str):
        super().__init__(error)
        self.code = code
