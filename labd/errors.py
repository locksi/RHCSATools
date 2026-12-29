class LabdError(Exception):
    """An error that is safe to send to the client.

    Codes: auth, invalid, not_found, conflict, limit (permanent); unavailable, failed (retryable).
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
