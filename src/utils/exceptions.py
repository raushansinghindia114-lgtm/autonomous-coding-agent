class InvalidGeneratedCode(ValueError):

    def __init__(self, code: str, error: str):
        super().__init__(error)
        self.code = code