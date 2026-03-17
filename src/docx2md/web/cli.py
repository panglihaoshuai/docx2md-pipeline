import argparse
import socket
import uvicorn


def _find_available_port(start: int = 7860, end: int = 7870) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("No available port in range")


def main() -> None:
    parser = argparse.ArgumentParser(description="Docx2md local web UI")
    parser.add_argument(
        "--port", type=int, default=7860, help="Port to bind (default 7860)"
    )
    args = parser.parse_args()

    port = args.port
    if port < 1 or port > 65535:
        raise SystemExit("Invalid port")

    if 7860 <= port <= 7870:
        port = _find_available_port(7860, 7870)
    else:
        port = _find_available_port(port, port)

    uvicorn.run("docx2md.web.server:app", host="127.0.0.1", port=port, reload=False)


if __name__ == "__main__":
    main()
