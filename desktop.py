"""Entry point of the Windows application (CPMS.exe): starts CPMS and opens the browser."""
import os
import socket
import threading
import webbrowser

from waitress import create_server

from cpms.app import create_app

HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "5050"))
URL = f"http://{HOST}:{PORT}"


def is_running() -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((HOST, PORT)) == 0


def open_browser() -> None:
    if os.environ.get("CPMS_BROWSER", "1") == "1":
        threading.Thread(target=webbrowser.open, args=(URL,)).start()


def main() -> None:
    if is_running():  # started twice: show the copy that is already open
        open_browser()
        return
    server = create_server(create_app({"PUBLIC_URL": URL}), host=HOST, port=PORT, threads=8)
    print(f"Campus Parking is running at {URL}\nClose this window to stop it.", flush=True)
    open_browser()
    server.run()


if __name__ == "__main__":
    main()
