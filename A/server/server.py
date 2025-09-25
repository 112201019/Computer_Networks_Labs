# non threaded server
import socket
import struct
import sys
import time
import select

UAP_HEADER_FMT = "!HBBIIQd" 
MAGIC = 0xC461
VERSION = 1

CMD_HELLO = 0
CMD_DATA = 1
CMD_ALIVE = 2
CMD_GOODBYE = 3

SESSION_TIMEOUT = 10  # seconds

def now():
    return time.time()

class Session:  
    def __init__(self, session_id, addr):
        self.session_id = session_id
        self.addr = addr
        self.expected_seq = 0
        self.logical_clock = 0
        self.last_activity = now()
        self.state = 'INIT'
        self.closed = False
    
    def update_clock(self, received_clock):
        self.logical_clock = max(self.logical_clock, received_clock) + 1
    
    def process_packet(self, cmd, seqno, data):
        self.last_activity = now()
        if self.state == 'INIT':
            if cmd == CMD_HELLO and seqno == 0:
                print(f"0x{self.session_id:x} [0] Session created")
                self.state = 'RECEIVE'
                self.expected_seq = 1
                return CMD_HELLO, self.expected_seq, b''
            else:
                self.closed = True
                return CMD_GOODBYE, seqno, b''
        elif self.state == 'RECEIVE':
            if cmd == CMD_DATA:
                self.handle_data(seqno, data)
                return CMD_ALIVE, seqno+1, b''
            elif cmd == CMD_GOODBYE:
                print(f"0x{self.session_id:x} [{seqno}] GOODBYE from client.")
                print(f"0x{self.session_id:x} Session closed")
                self.closed = True
                return CMD_GOODBYE, seqno, b''
            elif cmd == CMD_HELLO:
                print(f"0x{self.session_id:x} Protocol error: HELLO during session, closing session.")
                self.closed = True
                return CMD_GOODBYE, seqno, b''
            else:
                self.closed = True
                return CMD_GOODBYE, seqno, b''
        return None, None, None
    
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
        elif seqno == self.expected_seq -1:
            print(f"0x{self.session_id:x} [{seqno}] Duplicate packet!")
        else:
            print(f"0x{self.session_id:x} [{seqno}] Out-of-order packet! Closing.")
            self.closed = True

class Server:
    def __init__(self, port, host=''):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(self.addr)
        self.sock.setblocking(False)
        self.sessions = {}
        self.running = True
        print(f"Waiting on {host if host else 'all interfaces'} port {port}...")

    def send_packet(self, addr, cmd, seqno, session_id, logical_clock, data=b''):
        header = struct.pack(
            UAP_HEADER_FMT, MAGIC, VERSION, cmd, seqno,
            session_id, logical_clock, now())
        # print(header)
        self.sock.sendto(header + data, addr)

    def run(self):
        while self.running:
            # Prepare select lists
            rlist, _, _ = select.select([self.sock, sys.stdin], [], [], 0.5)
            if sys.stdin in rlist:
                line = sys.stdin.readline()
                if line == '' or line.strip() == 'q':
                    self.shutdown()
                    continue
            if self.sock in rlist:
                pkt, addr = self.sock.recvfrom(4096)
                if len(pkt) < 28:
                    continue
                hdr, data = pkt[:28], pkt[28:]
                magic, version, cmd, seqno, sess_id, logic, ts = struct.unpack(UAP_HEADER_FMT, hdr)
                if magic != MAGIC or version != VERSION:
                    continue
                if sess_id not in self.sessions:
                    self.sessions[sess_id] = Session(sess_id, addr)
                session = self.sessions[sess_id]
                session.update_clock(logic)
                if session.closed:
                    del self.sessions[sess_id]
                    continue
                to_send = session.process_packet(cmd, seqno, data)
                if to_send is None:
                    continue
                resp_cmd, resp_seq, resp_data = to_send
                self.send_packet(addr, resp_cmd, resp_seq, sess_id, session.logical_clock, resp_data)
                if session.closed:
                    del self.sessions[sess_id]
            
            # Check session timeouts
            now_time = now()
            to_delete = []
            for sid, sess in self.sessions.items():
                if now_time - sess.last_activity > SESSION_TIMEOUT:
                    print(f"0x{sid:x} Session timed out, sending GOODBYE")
                    self.send_packet(sess.addr, CMD_GOODBYE, sess.expected_seq, sid, sess.logical_clock)
                    to_delete.append(sid)
            for sid in to_delete:
                del self.sessions[sid]

    def shutdown(self):
        print("Shutting down server...")
        self.running = False 
        for sid, sess in self.sessions.items():
            self.send_packet(sess.addr, CMD_GOODBYE, sess.expected_seq, sid, sess.logical_clock)

if __name__ == "__main__":
    if len(sys.argv) not in [2,3]:
        print("Usage: ./server.py <port> [host]")
        sys.exit(1)
    port = int(sys.argv[1])
    host = sys.argv[2] if len(sys.argv) == 3 else ''
    server = Server(port, host)
    server.run()
