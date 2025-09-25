#threaded client
import socket
import struct
import threading
import time
import sys
import random

UAP_HEADER_FMT = "!HBBIIQd"
MAGIC = 0xC461
VERSION = 1

CMD_HELLO = 0
CMD_DATA = 1
CMD_ALIVE = 2
CMD_GOODBYE = 3

# Timeout for waiting for any server acknowledgment.
# Set to 5 seconds. If the server doesn't reply in this time, the client gives up.
ACK_TIMEOUT = 5.0

def now():
    return time.time()

class Client:
    def __init__(self, host, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.server = (host, port)
        self.session_id = random.getrandbits(32)
        self.seq = 0
        self.logical_clock = 0
        self.running = True
        self.start_time = now()
        
        self.ack_event = threading.Event()
        self.waiting_for_cmd = None
        self.lock = threading.Lock()

    def run(self):
        recv_thread = threading.Thread(target=self.receiver, daemon=True)
        recv_thread.start()

        self.ack_event.clear() 
        with self.lock:
            self.waiting_for_cmd = CMD_HELLO
        self.send_packet(CMD_HELLO, self.seq, b'')
        
        if not self.ack_event.wait(timeout=ACK_TIMEOUT):
            print(f"Timeout: No HELLO response from server within {ACK_TIMEOUT} seconds. Is the server running?")
            self.running = False
            return

        for line in sys.stdin:
            if not self.running:
                break
            if line.strip() == "q":
                break # Exit loop to send GOODBYE.

            self.seq += 1
            self.ack_event.clear()
            with self.lock:
                self.waiting_for_cmd = CMD_ALIVE
            
            self.send_packet(CMD_DATA, self.seq, line.encode())

            if not self.ack_event.wait(timeout=ACK_TIMEOUT):
                print(f"Timeout: No ALIVE received for seq {self.seq}. Terminating.")
                self.running = False
                break

        if self.running:
            print("eof")
            self.seq += 1
            self.ack_event.clear()
            with self.lock:
                self.waiting_for_cmd = CMD_GOODBYE
            self.send_packet(CMD_GOODBYE, self.seq, b'')
            self.ack_event.wait(timeout=2.0) 
            
    def send_packet(self, cmd, seqno, data):
        """Packs and sends a single UAP packet."""
        header = struct.pack(
            UAP_HEADER_FMT, MAGIC, VERSION, cmd, seqno, self.session_id,
            self.logical_clock, now())
        self.sock.sendto(header + data, self.server)
        self.logical_clock += 1

    def update_clock(self, received_clock):
        """Updates the logical clock based on a received message."""
        self.logical_clock = max(self.logical_clock, received_clock) + 1

    def receiver(self):
        """Listens for incoming packets and signals the main thread."""
        while self.running:
            try:
                pkt, _ = self.sock.recvfrom(4096)
                hdr, data = pkt[:28], pkt[28:]
                magic, version, cmd, seqno, sess_id, logic, ts = struct.unpack(UAP_HEADER_FMT, hdr)
                
                if magic != MAGIC or version != VERSION or sess_id != self.session_id:
                    continue

                self.update_clock(logic)

                with self.lock:
                    is_expected_reply = (cmd == self.waiting_for_cmd)

                if cmd == CMD_GOODBYE: # Server can send GOODBYE at any time
                    print("GOODBYE from server. Session closed.")
                    self.running = False
                    self.ack_event.set() # Unblock the main thread
                    break
                
                if is_expected_reply:
                    if cmd == CMD_HELLO:
                        print(f"Session started with server, session id {hex(sess_id)}")
                    elif cmd == CMD_ALIVE:
                        latency = now() - ts
                        print(f"ALIVE from server, seq no. {seqno}, latency {latency:.6f}s")
                    
                    self.ack_event.set() # Signal the main thread to proceed.

            except socket.error:
                break # Socket was likely closed
        
        self.running = False


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: ./client <host> <port>")
        sys.exit(1)
    host = sys.argv[1]
    port = int(sys.argv[2])
    client = Client(host, port)
    client.run()