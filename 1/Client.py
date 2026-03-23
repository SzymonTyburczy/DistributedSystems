import socket
import threading
import struct
import sys
import uuid

MSGLEN = 256
PORT = 12222
MCAST_GRP = '224.1.1.1'
SERVER_IP = '127.0.0.1'
class MySocket:
    def __init__(self, sock=None):
        self.sock = sock if sock else socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    def mysend(self, msg):
        if isinstance(msg, str): msg = msg.encode('utf-8')
        msg = msg.ljust(MSGLEN, b' ')
        self.sock.sendall(msg)

    def myreceive(self):
        data = self.sock.recv(MSGLEN)
        if not data: return None
        return data

def receive_udp_and_mcast():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('', PORT))
    mreq = struct.pack("4sl", socket.inet_aton(MCAST_GRP), socket.INADDR_ANY)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

    while True:
        data, addr = sock.recvfrom(1024)
        raw_msg = data.decode('utf-8').strip()

        if "|" in raw_msg:
            sender_id, content = raw_msg.split("|", 1)

            if sender_id == client_id:
                continue

            print(f"\r{content}")
            print("Ty: ", end="", flush=True)


nick = sys.argv[1] if len(sys.argv) > 1 else input("Podaj swój nick: ")
client_id = str(uuid.uuid4())[:8]
tcp_raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client_tcp = MySocket(tcp_raw)
client_tcp.sock.connect((SERVER_IP, PORT))
client_tcp.mysend(f"{client_id}|{nick}")

udp_send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
threading.Thread(target=receive_udp_and_mcast, daemon=True).start()


def tcp_rec():
    while True:
        raw_data = client_tcp.myreceive()
        if raw_data is None:
            break

        message = raw_data.decode('utf-8').strip()

        if "[UDP MULTIMEDIA]: " in message:
            actual_content = message.replace("[UDP MULTIMEDIA]: ", "")
            if "|" in actual_content:
                s_id, text = actual_content.split("|", 1)
                if s_id == client_id:
                    continue
                message = f"[UDP MULTIMEDIA]: {text}"

        print(f"\r{message}")
        print("Ty: ", end="", flush=True)

threading.Thread(target=tcp_rec, daemon=True).start()

print("Komendy: 'U tekst' (UDP), 'M tekst' (Multicast), tekst (TCP)")
while True:
    inp = input("Ty: ")
    if inp.startswith('U '):
        msg = f"{client_id}|[{nick} (UDP)]: {inp[2:]}"
        udp_send_sock.sendto(msg.encode(), (SERVER_IP, PORT))

    elif inp.startswith('M '):
        msg = f"{client_id}|[{nick} (MCAST)]: {inp[2:]}"
        udp_send_sock.sendto(msg.encode(), (MCAST_GRP, PORT))
    else:
        client_tcp.mysend(inp)