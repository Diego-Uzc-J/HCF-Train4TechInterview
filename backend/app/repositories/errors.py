class RepositoryError(Exception):
    """Base de los errores de la capa de persistencia."""


class SessionNotFound(RepositoryError):
    """La sesión no existe o pertenece a otro usuario."""


class InvalidTransition(RepositoryError):
    """El estado actual de la sesión no permite la transición pedida (409)."""

    def __init__(self, expected: str, actual: str):
        super().__init__(f"Se esperaba el estado {expected}, la sesión está en {actual}")
        self.expected = expected
        self.actual = actual
