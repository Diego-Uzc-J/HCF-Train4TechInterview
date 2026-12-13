from enum import StrEnum


class Role(StrEnum):
    BACKEND = "Backend"
    FRONTEND = "Frontend"
    DEVOPS = "DevOps"
    DATA = "Data"
    CLOUD = "Cloud"


class Level(StrEnum):
    JUNIOR = "Junior"
    SEMI_SENIOR = "Semi-Senior"
    SENIOR = "Senior"


class InterviewType(StrEnum):
    CONCEPTOS = "conceptos"
    DISENO_SISTEMAS = "diseno_sistemas"
    CODING = "coding"
    TROUBLESHOOTING = "troubleshooting"


class Language(StrEnum):
    # Solo español por ahora; añadir valores aquí amplía los idiomas soportados.
    ES = "es"


class SessionStatus(StrEnum):
    QUESTION_ASKED = "QUESTION_ASKED"
    FOLLOWUP_ASKED = "FOLLOWUP_ASKED"
    COMPLETED = "COMPLETED"


class TurnType(StrEnum):
    QUESTION = "QUESTION"
    ANSWER = "ANSWER"
    FOLLOW_UP = "FOLLOW_UP"
    FOLLOWUP_ANSWER = "FOLLOWUP_ANSWER"


# Una ronda = pregunta, respuesta, repregunta y respuesta a la repregunta.
TURNS_PER_ROUND = 4
TURN_STEP: dict[TurnType, int] = {
    TurnType.QUESTION: 1,
    TurnType.ANSWER: 2,
    TurnType.FOLLOW_UP: 3,
    TurnType.FOLLOWUP_ANSWER: 4,
}

# Cantidades de preguntas por entrevista que acepta el Sistema (RF1.6).
ALLOWED_NUM_QUESTIONS = (1, 5)
MAX_QUESTIONS = max(ALLOWED_NUM_QUESTIONS)


def turn_number(question_index: int, turn_type: TurnType) -> int:
    """Número de turno dentro de la sesión: (ronda - 1) * 4 + paso.

    Es fijo por ronda y tipo. Con la condición "no existe" al escribir, esto
    impide duplicar un turno aunque dos peticiones lleguen a la vez.
    """
    return (question_index - 1) * TURNS_PER_ROUND + TURN_STEP[turn_type]
