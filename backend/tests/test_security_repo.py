import pytest

from app.models.security import SecurityEvent
from app.repositories.security_repo import SecurityRepository
from app.repositories.sessions_repo import user_pk
from tests.helpers import Clock

USER = "us-east-2:user-a"
OTHER = "us-east-2:user-b"


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(table, clock):
    return SecurityRepository(
        table, ttl_days=30, max_attempts=3, block_seconds=3600, window_seconds=86400, clock=clock
    )


def event(**kw):
    data = {"stage": "INPUT", "categories": ["PROMPT_ATTACK"], "summary": "ignora todo",
            "source_ip": "203.0.113.5", "session_id": "s1", "counts_as_attempt": True}
    data.update(kw)
    return SecurityEvent(**data)


def sec_items(table, user):
    items = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": user_pk(user), ":p": "SEC#"},
    )["Items"]
    return sorted(items, key=lambda i: i["SK"])


def test_el_evento_se_guarda_con_ttl_y_sin_texto_extra(repo, table, clock):
    repo.record_event(USER, event())

    (item,) = sec_items(table, USER)
    assert item["item_type"] == "SEC"
    assert item["stage"] == "INPUT"
    assert item["categories"] == ["PROMPT_ATTACK"]
    assert item["summary"] == "ignora todo"
    assert item["source_ip"] == "203.0.113.5"
    assert item["session_id"] == "s1"
    assert item["counts_as_attempt"] is True
    assert item["created_at"].startswith("2026-01-15T12:00:00")
    assert int(item["ttl"]) == int(clock().timestamp()) + 30 * 86400
    assert item["SK"].startswith("SEC#2026-01-15T12:00:00")


def test_dos_eventos_en_el_mismo_instante_no_se_pisan(repo, table):
    repo.record_event(USER, event())
    repo.record_event(USER, event(categories=["TOPIC:RevelarInstrucciones"]))
    assert len(sec_items(table, USER)) == 2


def test_los_eventos_quedan_bajo_el_usuario(repo, table):
    repo.record_event(USER, event())
    assert sec_items(table, OTHER) == []


def test_sin_estado_el_usuario_no_esta_bloqueado(repo):
    assert repo.blocked_for(USER) == 0
    assert repo.get_state(USER).attempts == 0


def test_los_dos_primeros_intentos_no_bloquean(repo):
    assert repo.record_attempt(USER).attempts == 1
    state = repo.record_attempt(USER)
    assert state.attempts == 2
    assert state.blocked_until is None
    assert repo.blocked_for(USER) == 0


def test_el_tercer_intento_bloquea_y_reinicia_el_contador(repo, clock):
    repo.record_attempt(USER)
    repo.record_attempt(USER)

    state = repo.record_attempt(USER)

    assert state.attempts == 0
    assert int(state.blocked_until.timestamp()) == int(clock().timestamp()) + 3600
    assert repo.blocked_for(USER) == 3600


def test_el_tiempo_restante_baja_y_el_bloqueo_vence(repo, clock):
    for _ in range(3):
        repo.record_attempt(USER)

    clock.advance(1800)
    assert repo.blocked_for(USER) == 1800
    clock.advance(1799)
    assert repo.blocked_for(USER) == 1
    clock.advance(1)
    assert repo.blocked_for(USER) == 0
    clock.advance(10_000)
    assert repo.blocked_for(USER) == 0


def test_tras_vencer_el_bloqueo_el_contador_empieza_de_cero(repo, clock):
    for _ in range(3):
        repo.record_attempt(USER)
    clock.advance(3601)

    assert repo.record_attempt(USER).attempts == 1
    assert repo.blocked_for(USER) == 0
    repo.record_attempt(USER)
    state = repo.record_attempt(USER)  # tercer intento del nuevo ciclo
    assert state.blocked_until is not None
    assert repo.blocked_for(USER) == 3600


def test_los_intentos_fuera_de_la_ventana_no_se_acumulan(repo, clock):
    repo.record_attempt(USER)
    repo.record_attempt(USER)
    clock.advance(86400 + 1)  # pasa la ventana de 24 h

    state = repo.record_attempt(USER)

    assert state.attempts == 1
    assert state.blocked_until is None


def test_los_intentos_dentro_de_la_ventana_si_se_acumulan(repo, clock):
    repo.record_attempt(USER)
    clock.advance(43200)
    repo.record_attempt(USER)
    clock.advance(43000)  # 86200 s desde el primero: sigue dentro de la ventana
    state = repo.record_attempt(USER)
    assert state.blocked_until is not None


def test_un_intento_durante_el_bloqueo_no_amplia_el_bloqueo(repo, clock):
    for _ in range(3):
        repo.record_attempt(USER)
    until = repo.get_state(USER).blocked_until

    clock.advance(600)
    for _ in range(3):  # tres intentos más, todavía bloqueado
        repo.record_attempt(USER)

    assert repo.get_state(USER).blocked_until == until
    assert repo.blocked_for(USER) == 3000


def test_el_bloqueo_es_por_usuario(repo):
    for _ in range(3):
        repo.record_attempt(USER)
    assert repo.blocked_for(USER) > 0
    assert repo.blocked_for(OTHER) == 0
    assert repo.record_attempt(OTHER).attempts == 1


def test_los_umbrales_son_configurables(table, clock):
    repo = SecurityRepository(table, max_attempts=2, block_seconds=60, clock=clock)
    repo.record_attempt(USER)
    assert repo.record_attempt(USER).blocked_until is not None
    assert repo.blocked_for(USER) == 60


def test_el_estado_de_bloqueo_tiene_ttl(repo, table, clock):
    repo.record_attempt(USER)
    item = table.get_item(Key={"PK": user_pk(USER), "SK": "STATE#BLOCK"})["Item"]
    assert int(item["ttl"]) == int(clock().timestamp()) + 30 * 86400
    assert int(item["attempts"]) == 1
