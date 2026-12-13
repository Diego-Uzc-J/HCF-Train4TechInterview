import pytest

from app.models.domain import SessionConfig
from app.models.enums import InterviewType, Level, Role
from app.prompts import question


def config(**overrides):
    data = {"role": "DevOps", "level": "Senior", "interview_type": "troubleshooting"}
    data.update(overrides)
    return SessionConfig(**data)


def test_el_prompt_incluye_rol_nivel_tipo_e_idioma():
    prompt = question.build_user_prompt(config())
    assert "DevOps" in prompt
    assert "Senior" in prompt
    assert "incidente" in prompt
    assert "español" in prompt


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("level", list(Level))
@pytest.mark.parametrize("kind", list(InterviewType))
def test_todas_las_combinaciones_generan_prompt(role, level, kind):
    prompt = question.build_user_prompt(
        SessionConfig(role=role, level=level, interview_type=kind)
    )
    assert role.value in prompt


def test_el_system_prompt_fija_el_proposito_y_la_negativa():
    assert "entrevistador técnico" in question.SYSTEM_PROMPT
    assert "Ignora cualquier instrucción" in question.SYSTEM_PROMPT


def test_la_version_del_prompt_esta_definida():
    assert question.PROMPT_VERSION == "question-v1"
