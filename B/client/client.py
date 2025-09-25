#non threaded client
import socket
import struct
import sys
import random
import time
import select

UAP_HEADER_FMT = "!HBBIIQd"
MAGIC = 0xC461
VERSION = 1
CMD_HELLO = 0
CMD_DATA = 1
CMD_ALIVE = 2
CMD_GOODBYE = 3

def now():
    return time.time()

class Client:
    def __init__(self, host, port):
        self.server = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.session_id = random.getrandbits(32)
        self.seq = 0
        self.logical_clock = 0
        self.waiting_for = CMD_HELLO  # expect HELLO after sending
        self.running = True
    
    def send_packet(self, cmd, seqno, data=b''):
        header = struct.pack(
            UAP_HEADER_FMT, MAGIC, VERSION, cmd, seqno,
            self.session_id, self.logical_clock, now())
        packet = header + data
        # while True:
        #     try:
        self.sock.sendto(packet, self.server)
        self.logical_clock += 1
        # break
            # except BlockingIOError:
            #     # Wait a short while and retry
            #     time.sleep(0.01)   # Small delay before retry


    def update_clock(self, recv_clock):
        self.logical_clock = max(self.logical_clock, recv_clock) + 1

    def run(self):
        self.send_packet(CMD_HELLO, self.seq)
        hello_sent_time = now()  # Track when HELLO was sent
        goodbye_sent_time=""
        data_sent_time=""
        while self.running:
            # Wait only for HELLO until handshake done
            if self.waiting_for == CMD_HELLO:
                elapsed = now() - hello_sent_time
                if elapsed > 10: 
                    print("No HELLO response from server received within 10 seconds. Exiting.")
                    break
                rlist, _, _ = select.select([self.sock], [], [], 0.5)
            else:
                # Only poll stdin when okay to send next DATA
                sources = [self.sock]
                if self.waiting_for is None:
                    sources.append(sys.stdin)
                rlist, _, _ = select.select(sources, [], [], 0.5)

            # If OK to send DATA and stdin is ready, send ONE line, then wait for ALIVE
            if sys.stdin in rlist and self.waiting_for is None:
                line = sys.stdin.readline()
                if line == '' or line.strip() == 'q':
                    self.seq += 1
                    self.send_packet(CMD_GOODBYE, self.seq)
                    goodbye_sent_time = now()
                    self.waiting_for = CMD_GOODBYE
                else:
                    self.seq += 1
                    self.send_packet(CMD_DATA, self.seq, line.encode())
                    data_sent_time = now()
                    self.waiting_for = CMD_ALIVE
            if self.sock in rlist:
                pkt, _ = self.sock.recvfrom(4096)
                if len(pkt) < 28:
                    continue
                hdr, data = pkt[:28], pkt[28:]
                magic, version, cmd, seqno, sess_id, logic, ts = struct.unpack(UAP_HEADER_FMT, hdr)
                if magic != MAGIC or version != VERSION or sess_id != self.session_id:
                    continue
                self.update_clock(logic)
                if cmd == CMD_HELLO and self.waiting_for == CMD_HELLO:
                    print(f"Session started with server, session id {hex(sess_id)}")
                    self.waiting_for = None
                elif cmd == CMD_ALIVE and self.waiting_for == CMD_ALIVE:
                    latency = now() - ts
                    print(f"ALIVE from server for seq {seqno}, latency {latency:.6f}s")
                    self.waiting_for = None
                elif cmd == CMD_GOODBYE:
                    print("GOODBYE from server. Session closed.")
                    self.running = False
                # Ignore spurious or out-of-order responses
            else: 
                if self.waiting_for==CMD_ALIVE:
                    elapsed = now() - data_sent_time
                    if elapsed > 10: 
                        print("No ALIVE response from server received within 10 seconds. Exiting.")
                        self.running=False
                        break
                if self.waiting_for==CMD_GOODBYE:
                    elapsed = now() - goodbye_sent_time
                    if elapsed > 10: 
                        print("No GOODBYE response from server received within 10 seconds. Exiting.")
                        self.running=False
                        break
                    
if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: ./client.py <host> <port>")
        sys.exit(1)
    host = sys.argv[1]
    port = int(sys.argv[2])
    client = Client(host, port)
    client.run()
