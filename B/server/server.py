#threaded server
import socket
import struct
import threading
import time
import sys
import random

UAP_HEADER_FMT = "!HBBIIQd"  # 2+1+1+4+4+8+8 = 28 bytes
MAGIC = 0xC461
VERSION = 1

CMD_HELLO = 0
CMD_DATA = 1
CMD_ALIVE = 2
CMD_GOODBYE = 3

SESSION_TIMEOUT = 10  # seconds

def now():
    return time.time()

class Session(threading.Thread):
    def __init__(self, session_id, server, addr):
        threading.Thread.__init__(self, daemon=True)
        self.session_id = session_id
        self.server = server
        self.addr = addr
        self.inbox = []
        self.inbox_cv = threading.Condition()
        self.active = True
        self.expected_seq = 0
        self.logical_clock = 0
        self.last_activity = now()
        self.lock = threading.Lock()
    
    def queue_packet(self, pkt, raddr):
        with self.inbox_cv:
            self.inbox.append((pkt, raddr))
            self.inbox_cv.notify()
    
    def close(self):
        self.active = False
        # Wake up the thread, if waiting
        with self.inbox_cv:
            self.inbox_cv.notify()
    
    def run(self):
        state = 'INIT'
        while self.active:
            # Timeout for inactivity
            to_wait = max(0, SESSION_TIMEOUT - (now() - self.last_activity))
            with self.inbox_cv:
                if not self.inbox:
                    self.inbox_cv.wait(timeout=to_wait)
                if not self.active:
                    break
                if not self.inbox:
                    # Timed out
                    print(f"0x{self.session_id:x} Session timed out, sending GOODBYE")
                    self.send_goodbye()
                    break
                pkt, addr = self.inbox.pop(0)
            
            hdr, data = pkt[:28], pkt[28:]
            magic, version, cmd, seqno, sess_id, logic, ts = struct.unpack(UAP_HEADER_FMT, hdr)
            self.update_clock(logic)
            if magic != MAGIC or version != VERSION or sess_id != self.session_id:
                continue
            
            self.last_activity = now()
            
            if state == 'INIT':
                if cmd == CMD_HELLO and seqno == 0:
                    print(f"0x{self.session_id:x} [0] Session created")
                    self.send_hello(seqno)
                    state = 'RECEIVE'
                    self.expected_seq = 1
                else:
                    print(f"0x{self.session_id:x} Protocol error, closing session (HELLO expected).")
                    self.send_goodbye()
                    break
            elif state == 'RECEIVE':
                if cmd == CMD_DATA:
                    self.handle_data(seqno, data)
                    self.send_alive(seqno+1)
                elif cmd == CMD_GOODBYE:
                    print(f"0x{self.session_id:x} [{seqno}] GOODBYE from client.")
                    print(f"0x{self.session_id:x} Session closed")
                    self.send_goodbye()
                    break
                elif cmd == CMD_HELLO:
                    print(f"0x{self.session_id:x} Protocol error: HELLO during session, closing session.")
                    self.send_goodbye()
                    break
                else:
                    print(f"0x{self.session_id:x} Unknown command, closing session.")
                    self.send_goodbye()
                    break
        
        self.server.remove_session(self.session_id)

    def handle_data(self, seqno, data):
        if seqno == self.expected_seq:
            self.expected_seq += 1
            text = data.decode('utf-8', errors='replace')
            print(f"0x{self.session_id:x} [{seqno}] {text.strip()}")
        elif seqno > self.expected_seq:
            for lost in range(self.expected_seq, seqno):
                print(f"0x{self.session_id:x} [{lost}] Lost packet!")
            self.expected_seq = seqno + 1
            text = data.decode('utf-8', errors='replace')
            print(f"0x{self.session_id:x} [{seqno}] {text.strip()}")
        elif seqno == self.expected_seq - 1:
            print(f"0x{self.session_id:x} [{seqno}] Duplicate packet!")
        else:
            print(f"0x{self.session_id:x} [{seqno}] Out-of-order packet! Closing.")
            self.send_goodbye()
            self.active = False

    def send_hello(self, seqno):
        self.send_packet(CMD_HELLO, seqno, b'')

    def send_alive(self, seqno):
        self.send_packet(CMD_ALIVE, seqno, b'')

    def send_goodbye(self):
        self.send_packet(CMD_GOODBYE, self.expected_seq, b'')

    def send_packet(self, cmd, seqno, data):
        header = struct.pack(
            UAP_HEADER_FMT, MAGIC, VERSION, cmd, seqno, self.session_id,
            self.logical_clock, now())
        self.server.sock.sendto(header + data, self.addr)
        self.logical_clock += 1

    def update_clock(self, received_clock):
        self.logical_clock = max(self.logical_clock, received_clock) + 1

class Server:
    def __init__(self, port, host=''):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sessions = {}
        self.sock.settimeout(1.0)  # <- Add this line
        self.lock = threading.Lock()
        self.running = True
        print(f"Waiting on {host if host else 'all interfaces'} port {port}...")

    
    def remove_session(self, session_id):
        with self.lock:
            if session_id in self.sessions:
                del self.sessions[session_id]
    
    def shutdown(self):
        self.running = False
        with self.lock:
            for sess in list(self.sessions.values()):
                sess.send_goodbye()
                sess.close()
    
    def mainloop(self):
        while self.running:
            try:
                pkt, addr = self.sock.recvfrom(4096)
                hdr = pkt[:28]
                _, _, _, _, sess_id, _, _ = struct.unpack(UAP_HEADER_FMT, hdr)
                with self.lock:
                    if sess_id not in self.sessions:
                        sess = Session(sess_id, self, addr)
                        self.sessions[sess_id] = sess
                        sess.queue_packet(pkt, addr)
                        sess.start()
                    else:
                        self.sessions[sess_id].queue_packet(pkt, addr)
            except socket.timeout:
                # timeout triggers periodically to check self.running
                continue
            except Exception as e:
                continue
def stdin_monitor(server):
    for line in sys.stdin:
        if line.strip() == "q":
            break
    server.shutdown()

if __name__ == "__main__":
    if len(sys.argv) not in [2, 3]:
        print("Usage: ./server <port> [host]")
        print("       If host is not provided, binds to all interfaces (0.0.0.0)")
        sys.exit(1)
    port = int(sys.argv[1])
    host = sys.argv[2] if len(sys.argv) == 3 else ''  # '' means all interfaces
    server = Server(port, host)
    threading.Thread(target=stdin_monitor, args=(server,), daemon=True).start()
    server.mainloop()
