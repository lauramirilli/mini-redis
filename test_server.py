import time

import pytest

from server import aplicar_comando, dicionario, heap, parsear, validar_set


@pytest.fixture(autouse=True)
def limpar_estado():
    dicionario.clear()
    heap.clear()


# --- parsear ---

def test_parsear_separa_comando_e_args():
    assert parsear("set nome Laura") == ("SET", ["nome", "Laura"])


def test_parsear_comando_sem_args():
    assert parsear("GET") == ("GET", [])


# --- validar_set ---

def test_validar_set_sem_ttl_e_valido():
    assert validar_set(["nome", "Laura"]) is None


def test_validar_set_com_ex_e_valido():
    assert validar_set(["nome", "Laura", "EX", "10"]) is None


def test_validar_set_com_pxat_e_valido():
    assert validar_set(["nome", "Laura", "PXAT", "1791931369841"]) is None


def test_validar_set_opcao_minuscula_e_valida():
    assert validar_set(["nome", "Laura", "ex", "10"]) is None


def test_validar_set_quantidade_errada():
    assert validar_set(["nome", "Laura", "c"]) == "ERR syntax error\n"


def test_validar_set_opcao_desconhecida():
    assert validar_set(["nome", "Laura", "c", "d"]) == "ERR syntax error\n"


def test_validar_set_numero_nao_inteiro():
    assert validar_set(["nome", "Laura", "EX", "abc"]) == (
        "ERR value is not an integer or out of range\n"
    )


def test_validar_set_numero_zero():
    assert validar_set(["nome", "Laura", "EX", "0"]) == (
        "ERR invalid expire time in 'set' command\n"
    )


def test_validar_set_numero_negativo():
    assert validar_set(["nome", "Laura", "EX", "-5"]) == (
        "ERR invalid expire time in 'set' command\n"
    )


# --- SET ---

def test_set_sem_ttl():
    aplicar_comando("SET nome Laura")
    assert dicionario["nome"] == ("Laura", -1)


def test_set_com_ex_calcula_expiracao():
    agora = time.time() * 1000
    aplicar_comando("SET nome Laura EX 10")
    valor, quando_expira = dicionario["nome"]
    assert valor == "Laura"
    assert agora < quando_expira <= agora + 10000 + 1


def test_set_com_ex_entra_no_heap():
    quando_expira = aplicar_comando("SET nome Laura EX 10")
    assert heap[0] == (quando_expira, "nome")


def test_set_com_pxat_usa_numero_direto():
    aplicar_comando("SET nome Laura PXAT 1791931369841")
    assert dicionario["nome"] == ("Laura", 1791931369841)


def test_set_sem_ttl_nao_entra_no_heap():
    aplicar_comando("SET nome Laura")
    assert heap == []


# --- DEL ---

def test_del_uma_chave_existente():
    aplicar_comando("SET nome Laura")
    assert aplicar_comando("DEL nome") == 1
    assert "nome" not in dicionario


def test_del_chave_inexistente():
    assert aplicar_comando("DEL chave_que_nao_existe") == 0


def test_del_varias_chaves_conta_so_as_existentes():
    aplicar_comando("SET a 1")
    aplicar_comando("SET c 3")
    assert aplicar_comando("DEL a b c") == 2
    assert dicionario == {}