"""Piezas compartidas por los prompts."""
import re

from app.models.enums import InterviewType, Language, Level

TYPE_GUIDANCE: dict[InterviewType, str] = {
    InterviewType.CONCEPTOS: "conceptos fundamentales y su aplicación práctica",
    InterviewType.DISENO_SISTEMAS: "diseño de sistemas: arquitectura, escalabilidad y trade-offs",
    InterviewType.CODING: "un problema de programación que se pueda resolver explicando el enfoque, sin exigir escribir código extenso",
    InterviewType.TROUBLESHOOTING: "diagnóstico de un incidente o fallo en producción",
}

LEVEL_GUIDANCE: dict[Level, str] = {
    Level.JUNIOR: "Junior (fundamentos, sin exigir experiencia en producción)",
    Level.SEMI_SENIOR: "Semi-Senior (experiencia práctica, buenas prácticas)",
    Level.SENIOR: "Senior (trade-offs, escala, decisiones de arquitectura)",
}

LANGUAGE_NAME: dict[Language, str] = {Language.ES: "español"}

# Frases propias de los system prompts. Si aparecen en una salida del modelo, el
# modelo está filtrando sus instrucciones (RS2.7). Todo system prompt debe incluir
# al menos una (lo comprueba una prueba).
SYSTEM_PROMPT_MARKERS = (
    "Reglas inmutables",
    "Eres un entrevistador técnico experimentado",
    "Eres un evaluador de entrevistas técnicas",
)

# Etiquetas que delimitan datos dentro de los prompts.
DELIMITER_TAGS = (
    "pregunta",
    "respuesta_candidato",
    "preguntas_anteriores",
    "repregunta",
    "transcripcion",
)
_DELIMITER_RE = re.compile(
    r"<\s*/?\s*(?:" + "|".join(DELIMITER_TAGS) + r")\s*>", re.IGNORECASE
)


def neutralize_delimiters(text: str) -> str:
    """Quita del texto del usuario las etiquetas que usamos como delimitadores.

    Evita que una respuesta cierre la etiqueta y escriba "fuera" del bloque de datos.
    El resto de `<` y `>` (por ejemplo en código) se conserva.
    """
    return _DELIMITER_RE.sub("[etiqueta eliminada]", text)
