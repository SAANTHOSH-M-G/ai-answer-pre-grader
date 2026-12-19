"""Run the pre-grader with a production web server (Waitress).

    python backend/server.py

Set HOST=0.0.0.0 in .env to let other computers on the college network
connect (see README, "Serving the college network").
"""

import socket

import config
from app import create_app


def lan_addresses():
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addresses.add(ip)
    except OSError:
        pass
    return sorted(addresses)


def main():
    from waitress import serve

    app = create_app()

    print("\n==============================================")
    print(" AI ANSWER PRE-GRADER")
    print("==============================================")
    print(f" Open in your browser:  http://127.0.0.1:{config.PORT}")
    if config.HOST in ("0.0.0.0", "::"):
        for ip in lan_addresses():
            print(f" Other computers:       http://{ip}:{config.PORT}")
    print(f" Model: {config.MODEL}   Reading: {config.OCR_ENGINE} ({config.VISION_MODEL})")
    print(" Keep this window open while the app is in use.")
    print("==============================================\n")

    serve(app, host=config.HOST, port=config.PORT, threads=8,
          max_request_body_size=int(config.MAX_UPLOAD_MB * 1024 * 1024) + 1024 * 1024)


if __name__ == "__main__":
    main()
