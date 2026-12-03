import time

import pytest

from server import (
    ErroProtocolo,
    aplicar_comando,
    dicionario,
    escrever_comando_resp,
    heap,
    ler_comando_resp,
    validar_set,
)


@pytest.fixture(autouse=True)
def limpar_estado():
    dicionario.clear()
    heap.clear()


# --- ler_comando_resp ---

def test_ler_comando_completo():
    buffer = b"*3\r\n$3\r\nSET\r\n$4\r\nnome\r\n$5\r\nLaura\r\n"
    assert ler_comando_resp(buffer) == (["SET", "nome", "Laura"], 34)


def test_ler_comando_incompleto_devolve_none():
    assert ler_comando_resp(b"*3\r\n$3\r\nSET\r\n$4\r\nno") is None


def test_ler_comando_sem_cabecalho_completo_devolve_none():
    assert ler_comando_resp(b"*3") is None


def test_ler_so_o_primeiro_de_dois_comandos():
    buffer = b"*1\r\n$4\r\nPING\r\n*1\r\n$4\r\nPING\r\n"
    assert ler_comando_resp(buffer) == (["PING"], 14)


def test_ler_valor_com_espaco():
    buffer = b"*3\r\n$3\r\nSET\r\n$4\r\nnome\r\n$11\r\nLaura Silva\r\n"
    partes, _ = ler_comando_resp(buffer)
    assert partes == ["SET", "nome", "Laura Silva"]


def test_ler_valor_com_acento():
    buffer = "*2\r\n$3\r\nGET\r\n$5\r\njoão\r\n".encode("utf-8")
    partes, _ = ler_comando_resp(buffer)
    assert partes == ["GET", "joão"]


def test_ler_buffer_vazio_devolve_none():
    assert ler_comando_resp(b"") is None


def test_ler_dolar_ainda_nao_chegou_devolve_none():
    assert ler_comando_resp(b"*3\r\n") is None


def test_ler_string_vazia_e_valida():
    assert ler_comando_resp(b"*2\r\n$3\r\nGET\r\n$0\r\n\r\n") == (["GET", ""], 19)


# --- erros de protocolo ---

def test_erro_sem_asterisco():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"GET nome\r\n")


def test_erro_quantidade_nao_numerica():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*abc\r\n")


def test_erro_array_vazio():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*0\r\n")


def test_erro_array_negativo():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*-1\r\n")


def test_erro_sem_dolar():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*1\r\nGET\r\n")


def test_erro_tamanho_nao_numerico():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*1\r\n$abc\r\nGET\r\n")


def test_erro_tamanho_negativo():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*1\r\n$-5\r\nGET\r\n")


def test_erro_utf8_invalido():
    with pytest.raises(ErroProtocolo):
        ler_comando_resp(b"*1\r\n$1\r\n\xc3\r\n")


# --- escrever_comando_resp ---

def test_escrever_comando():
    assert escrever_comando_resp(["SET", "nome", "Laura"]) == (
        "*3\r\n$3\r\nSET\r\n$4\r\nnome\r\n$5\r\nLaura\r\n"
    )


def test_escrever_e_ler_de_volta():
    partes = ["SET", "nome", "Laura Silva"]
    texto = escrever_comando_resp(partes)
    lidas, consumidos = ler_comando_resp(texto.encode("utf-8"))
    assert lidas == partes
    assert consumidos == len(texto.encode("utf-8"))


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
    assert validar_set(["nome", "Laura", "c"]) == "ERR syntax error"


def test_validar_set_opcao_desconhecida():
    assert validar_set(["nome", "Laura", "c", "d"]) == "ERR syntax error"


def test_validar_set_numero_nao_inteiro():
    assert validar_set(["nome", "Laura", "EX", "abc"]) == (
        "ERR value is not an integer or out of range"
    )


def test_validar_set_numero_zero():
    assert validar_set(["nome", "Laura", "EX", "0"]) == (
        "ERR invalid expire time in 'set' command"
    )


def test_validar_set_numero_negativo():
    assert validar_set(["nome", "Laura", "EX", "-5"]) == (
        "ERR invalid expire time in 'set' command"
    )


# --- SET ---

def test_set_sem_ttl():
    aplicar_comando(["SET", "nome", "Laura"])
    assert dicionario["nome"] == ("Laura", -1)


def test_set_valor_com_espaco():
    aplicar_comando(["SET", "nome", "Laura Silva"])
    assert dicionario["nome"] == ("Laura Silva", -1)


def test_set_com_ex_calcula_expiracao():
    agora = time.time() * 1000
    aplicar_comando(["SET", "nome", "Laura", "EX", "10"])
    valor, quando_expira = dicionario["nome"]
    assert valor == "Laura"
    assert agora < quando_expira <= agora + 10000 + 1


def test_set_com_ex_entra_no_heap():
    quando_expira = aplicar_comando(["SET", "nome", "Laura", "EX", "10"])
    assert heap[0] == (quando_expira, "nome")


def test_set_com_pxat_usa_numero_direto():
    aplicar_comando(["SET", "nome", "Laura", "PXAT", "1791931369841"])
    assert dicionario["nome"] == ("Laura", 1791931369841)


def test_set_sem_ttl_nao_entra_no_heap():
    aplicar_comando(["SET", "nome", "Laura"])
    assert heap == []


# --- DEL ---

def test_del_uma_chave_existente():
    aplicar_comando(["SET", "nome", "Laura"])
    assert aplicar_comando(["DEL", "nome"]) == 1
    assert "nome" not in dicionario


def test_del_chave_inexistente():
    assert aplicar_comando(["DEL", "chave_que_nao_existe"]) == 0


def test_del_varias_chaves_conta_so_as_existentes():
    aplicar_comando(["SET", "a", "1"])
    aplicar_comando(["SET", "c", "3"])
    assert aplicar_comando(["DEL", "a", "b", "c"]) == 2
    assert dicionario == {}