import socket
import threading

MSGLEN = 256
PORT = 12222
MCAST_GRP = '224.1.1.1'

clients_list = []
clients_lock = threading.Lock()

class MySocket:
    def __init__(self, sock=None):
        self.sock = sock if sock else socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.nick = "Nołname"
        self.client_id = None

    def mysend(self, msg):
        if isinstance(msg, str): msg = msg.encode('utf-8')
        msg = msg.ljust(MSGLEN, b' ')
        self.sock.sendall(msg)

    def myreceive(self):
        data = self.sock.recv(MSGLEN)
        if not data:
            raise RuntimeError("Połączenie przerwane")
        return data


def broadcast_to_all(message, exclude_sock=None):
    if isinstance(message, str): message = message.encode('utf-8')
    with clients_lock:
        for client in clients_list:
            if client != exclude_sock:
                try:
                    client.mysend(message)
                except:
                    pass


def udp_server_listener():
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    udp_sock.bind(('', PORT))
    print(f"[UDP] Kanał multimedialny aktywny na porcie {PORT}")

    while True:
        try:
            data, addr = udp_sock.recvfrom(1024)
            raw_msg = data.decode('utf-8')

            sender_id = None
            if "|" in raw_msg:
                sender_id, _ = raw_msg.split("|", 1)

            exclude_s = None
            with clients_lock:
                for c in clients_list:
                    if hasattr(c, 'client_id') and c.client_id == sender_id:
                        exclude_s = c
                        break

            print(f"[UDP] {raw_msg}")
            broadcast_to_all(b"[UDP MULTIMEDIA]: " + data, exclude_sock=exclude_s)
        except:
            break


def handle_tcp_client(wrapped_socket):
    try:
        nick_data = wrapped_socket.myreceive()
        wrapped_socket.client_id, wrapped_socket.nick = nick_data.decode('utf-8').strip().split("|", 1)

        if wrapped_socket.nick[-1].lower() != "a":
            powitanie = f"--- {wrapped_socket.nick}, {wrapped_socket.client_id} dołączył do czatu ---"
        else:
            powitanie = f"--- {wrapped_socket.nick} dołączyła do czatu ---"

        print(powitanie)
        broadcast_to_all(powitanie)

        while True:
            data = wrapped_socket.myreceive().decode('utf-8').strip()
            full_msg = f"[{wrapped_socket.nick} (ID: {wrapped_socket.client_id}]: {data}"
            print(full_msg)
            broadcast_to_all(full_msg, exclude_sock=wrapped_socket)
    except:
        print(f"Klient {wrapped_socket.nick} opuścił czat.")
    finally:
        with clients_lock:
            if wrapped_socket in clients_list:
                clients_list.remove(wrapped_socket)
        wrapped_socket.sock.close()


tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
tcp_sock.bind(('', PORT))
tcp_sock.listen(5)
tcp_sock.settimeout(1.0)

threading.Thread(target=udp_server_listener, daemon=True).start()

print("Serwer uruchomiony (TCP + UDP).")
print("Naciśnij Ctrl+C, aby zakończyć pracę.")

try:
    while True:
        try:
            raw_s, addr = tcp_sock.accept()
            wrapped = MySocket(raw_s)
            with clients_lock:
                clients_list.append(wrapped)
            threading.Thread(target=handle_tcp_client, args=(wrapped,), daemon=True).start()
        except socket.timeout:
            continue
except KeyboardInterrupt:
    print("\n[SYSTEM]: Zamykanie serwera...")
finally:
    tcp_sock.close()