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
    FINAL_ANSWER = "FINAL_ANSWER"


# Número fijo de turno por tipo. Con la condición "no existe" al escribir,
# esto impide duplicar un turno aunque dos peticiones lleguen a la vez.
TURN_NUMBER: dict[TurnType, int] = {
    TurnType.QUESTION: 1,
    TurnType.ANSWER: 2,
    TurnType.FOLLOW_UP: 3,
    TurnType.FINAL_ANSWER: 4,
}

# Transiciones permitidas de la máquina de estados (RF6.1).
NEXT_STATUS: dict[SessionStatus, SessionStatus] = {
    SessionStatus.QUESTION_ASKED: SessionStatus.FOLLOWUP_ASKED,
    SessionStatus.FOLLOWUP_ASKED: SessionStatus.COMPLETED,
}
