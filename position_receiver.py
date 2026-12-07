import socket
import sys
import time

HOST = "127.0.0.1"
PORT = 5005
STALE_SECONDS = 1.0
LINE_WIDTH = 40


def show(text):
    sys.stdout.write("\r" + text.ljust(LINE_WIDTH))
    sys.stdout.flush()


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, PORT))
    sock.settimeout(0.1)
    print(f"Listening on {HOST}:{PORT} (Ctrl+C to exit)")
    show("No data")
    last_update = None
    try:
        while True:
            try:
                data, _ = sock.recvfrom(1024)
            except (socket.timeout, OSError):
                if last_update is not None and time.monotonic() - last_update > STALE_SECONDS:
                    show("No data")
                    last_update = None
                continue
            try:
                x, y, d = data.decode("ascii").strip().split(",")
            except ValueError:
                continue
            show(f"X={x}  Y={y}  D={d}m")
            last_update = time.monotonic()
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
        print()


if __name__ == "__main__":
    main()
