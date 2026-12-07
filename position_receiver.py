import socket

HOST = "127.0.0.1"
PORT = 5005


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, PORT))
    sock.settimeout(0.5)
    print(f"Listening on {HOST}:{PORT} (Ctrl+C to exit)", flush=True)
    try:
        while True:
            try:
                data, _ = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                continue
            try:
                x, y, d = data.decode("ascii").strip().split(",")
                print(f"X={x} Y={y} D={d}m", flush=True)
            except ValueError:
                print(f"Invalid message: {data!r}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    main()
