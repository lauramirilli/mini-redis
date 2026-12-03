import socket
import selectors
import time
import heapq
import os
import sys
import signal
import traceback

# Configurações de endereço e porta
HOST = '127.0.0.1'  # 'localhost' (escuta apenas conexões locais)
PORT = 65432        # Portas acima de 1023 não exigem privilégios de administrador
dicionario = dict()
heap = []

sel = selectors.DefaultSelector()

COMANDOS = {
          #mínimo e máximo de argumentos que o comando recebe
    'GET': (1, 1),
    'DEL': (1, None),
    'SET': (2, None),
}

class ErroProtocolo(Exception):
    pass

def validar_set(args):
    if len(args) == 2:
        return None
    if len(args) != 4:
        return "ERR syntax error\n"
    
    opcao = args[2]
    if opcao.upper() not in ("EX", "PXAT"):
        return "ERR syntax error\n"
    
    try:
        numero = int(args[3])
    except ValueError:
        return "ERR value is not an integer or out of range\n"

    if numero <= 0:
        return "ERR invalid expire time in 'set' command\n"
    
    return None

def aplicar_comando(partes):
    comando = partes[0].upper()
    args = partes[1:]
    chave = args[0]
    quando_expira = -1

    if len(args) == 4:
        opcao = args[2].upper()
        numero = int(args[3])
        if opcao == "EX":
            quando_expira = int(time.time() * 1000 + numero * 1000)
        elif opcao == "PXAT":
            quando_expira = numero

    if comando == 'SET':
        valor = args[1]
        if quando_expira != -1:
            heapq.heappush(heap, (quando_expira, chave))
        dicionario[chave] = (valor, quando_expira)
        return quando_expira
    elif comando == 'DEL':
        apagados = 0
        for chave in args:
            if chave in dicionario:
                dicionario.pop(chave)
                apagados += 1
        return apagados

def resp_simples(texto):
    return f"+{texto}\r\n"

def resp_erro(texto):
    return f"-{texto}\r\n"

def resp_inteiro(numero):
    return f":{numero}\r\n"

def resp_bulk(texto):
    return f"${len(texto.encode('utf-8'))}\r\n{texto}\r\n"

def resp_nil():
    return f"$-1\r\n"

def ler_comando_resp(buffer):
    if buffer and buffer[0:1] != b"*":
        raise ErroProtocolo("Protocol error: expected '*'")

    fim = buffer.find(b"\r\n")

    if fim == -1:
        return None

    try:
        qnt_args = int(buffer[1:fim])
    except ValueError:
        raise ErroProtocolo("Protocol error: invalid multibulk length")

    if qnt_args < 1:
        raise ErroProtocolo("Protocol error: invalid multibulk length")

    pos = fim + 2
    args = []

    for _ in range(qnt_args):
        if pos < len(buffer) and buffer[pos:pos + 1] != b"$":
            raise ErroProtocolo("Protocol error: expected '$'")
        
        fim = buffer.find(b"\r\n", pos)
        if fim == -1:
            return None

        try:
            numero = int(buffer[pos + 1:fim])
        except ValueError:
            raise ErroProtocolo("Protocol error: invalid bulk length")

        if numero < 0:
            raise ErroProtocolo("Protocol error: invalid bulk length")
        
        inicio = fim + 2
        final = inicio + numero

        if final + 2 > len(buffer):
            return None

        try:
            args.append(buffer[inicio:final].decode("utf-8"))
        except ValueError:
            raise ErroProtocolo("Protocol error: invalid UTF-8")
        
        pos = final + 2

    return args, pos

def escrever_comando_resp(partes):
    texto = f"*{len(partes)}\r\n"
    for parte in partes:
        texto += resp_bulk(parte)
    return texto

def aceitar_conexao(server_socket):

    client_socket, endereco = server_socket.accept()
    print(f"[+] Conexão aceita de {endereco}")

    client_socket.setblocking(False)

    dado_extra = {"buffer": b""}
    sel.register(client_socket, selectors.EVENT_READ, dado_extra)

def atender_cliente(client_socket, dado_extra, arquivo_log):

    data = client_socket.recv(1024)

    if not data:
        print("[-] Cliente desconectou")
        sel.unregister(client_socket)
        client_socket.close()
        return

    dado_extra["buffer"] += data

    while True:
        try:
            resultado = ler_comando_resp(dado_extra["buffer"])
        except ErroProtocolo as erro:
            client_socket.sendall(resp_erro(f"ERR {erro}").encode('utf-8'))
            sel.unregister(client_socket)
            client_socket.close()
            return

        if resultado is None:
            break
        partes, consumidos = resultado
        dado_extra["buffer"] = dado_extra["buffer"][consumidos:]
        comando = partes[0].upper()
        args = partes[1:]

        try:
            if comando not in COMANDOS:
                resposta = resp_erro(f"ERR unknown command '{comando.lower()}', with args beginning with: {' '.join(args)}")

            elif len(args) < COMANDOS[comando][0] or (COMANDOS[comando][1] is not None and len(args) > COMANDOS[comando][1]):
                resposta = resp_erro(f"ERR wrong number of arguments for '{comando.lower()}' command")
            
            else:
                chave = args[0]
                resposta = ""

                if comando == 'SET':
                    erro = validar_set(args)
                    if erro:
                        resposta = resp_erro(erro)
                    else:
                        quando_expira = aplicar_comando(partes)
                        valor = args[1]
                        if quando_expira != -1:
                            comando_log = ["SET", chave, valor, "PXAT", str(quando_expira)]
                            arquivo_log.write(escrever_comando_resp(comando_log))
                        else:
                            arquivo_log.write(escrever_comando_resp(partes))
                        arquivo_log.flush()
                        os.fsync(arquivo_log.fileno())
                        resposta = resp_simples("OK")
                elif comando == 'GET':
                    if chave not in dicionario:
                        resposta = resp_nil()
                    else:
                        valor, quando_expira = dicionario.get(chave, ("(nil)", -1))
                        agora = time.time() * 1000
                        if quando_expira == -1 or agora <= quando_expira:
                            resposta = resp_bulk(valor)
                        else:
                            dicionario.pop(chave)
                            resposta = resp_nil()
                elif comando == 'DEL':
                    apagados = aplicar_comando(partes)
                    if apagados > 0:
                        arquivo_log.write(escrever_comando_resp(partes))
                        arquivo_log.flush()
                        os.fsync(arquivo_log.fileno())
                    resposta = resp_inteiro(apagados)
                
        except Exception as erro:
            traceback.print_exc()
            resposta = resp_erro("ERR")

        print(f"[Recebido]: {partes!r}")
                    
        # Envia os dados de volta para o cliente (Echo)
        client_socket.sendall(resposta.encode('utf-8'))

def expirar_chaves():
    agora = time.time() * 1000
    while heap and heap[0][0] < agora:
        quando_expira_heap, chave_heap = heapq.heappop(heap)
        if chave_heap in dicionario and dicionario[chave_heap][1] == quando_expira_heap:
            dicionario.pop(chave_heap)

def tratar_sinal(signum, frame):
    print("\n[*] Sinal de encerramento recebido...")
    arquivo_log.close()
    sel.close()
    server_socket.close()
    sys.exit(0)

if __name__ == "__main__":
    arquivo_log = open('log.aof', 'a')

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind((HOST, PORT))
    server_socket.listen()
    server_socket.setblocking(False)

    sel.register(server_socket, selectors.EVENT_READ, None)

    signal.signal(signal.SIGINT, tratar_sinal)
    signal.signal(signal.SIGTERM, tratar_sinal)

    with open('log.aof', 'rb') as log:
        buffer = log.read()

    while True:
        resultado = ler_comando_resp(buffer)
        if resultado is None:
            break
        partes, consumidos = resultado
        buffer = buffer[consumidos:]
        aplicar_comando(partes)

    while True:
        eventos = sel.select(timeout=1)

        expirar_chaves()

        for key, mask in eventos:
            socket_pronto = key.fileobj
            dado_extra = key.data

            if dado_extra is None:
                aceitar_conexao(socket_pronto)
            else:
                atender_cliente(socket_pronto, dado_extra, arquivo_log)
        