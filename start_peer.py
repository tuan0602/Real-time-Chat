"""
start_peer
~~~~~~~~~~

Mỗi peer là 1 process độc lập gồm:
  - HTTP server phục vụ browser (login.html, chat.html, API)
  - P2P communication qua HTTP (gửi/nhận tin nhắn trực tiếp giữa các peer)
  - Proxy các API channel lên tracker (tránh lỗi cookie bị lẫn)

Chạy:
  python start_peer.py --user tuan --server-port 9001
  python start_peer.py --user nguyen --server-port 9002

Browser:
  http://localhost:9001/login.html  ← tuan
  http://localhost:9002/login.html  ← nguyen
"""

import socket
import threading
import json
import argparse
import sys
import time
import os
from urllib.parse import unquote_plus

# ──────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────

TRACKER_HOST = '127.0.0.1'
TRACKER_PORT = 2026

# State
current_user = None
my_ip = '127.0.0.1'
my_port = None

# inbox: tin chưa đọc — clear sau mỗi /poll
# history: toàn bộ lịch sử P2P — không bao giờ clear
inbox = []
history = []
inbox_lock = threading.Lock()

# Danh sách peers đã biết {user: {ip, port}}
known_peers = {}
known_peers_lock = threading.Lock()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Đọc USER_DB từ file db/users.json — nguồn duy nhất cho cả tracker và peer
def load_users():
    users_file = os.path.join(BASE_DIR, 'db', 'users.json')
    try:
        with open(users_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

USER_DB = load_users()
def _history_file():
    os.makedirs(os.path.join(BASE_DIR, 'db', 'p2p_history'), exist_ok=True)
    return os.path.join(BASE_DIR, 'db', 'p2p_history', f'{current_user}.json')

def load_history():
    global history
    try:
        path = _history_file()
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                history = json.load(f)
            print(f"[Peer] Loaded {len(history)} tin nhắn từ lịch sử")
    except Exception as e:
        print(f"[Peer] Lỗi load history: {e}")

def save_history():
    try:
        with open(_history_file(), 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Peer] Lỗi save history: {e}")

# ──────────────────────────────────────────────
# HTTP helpers
# ──────────────────────────────────────────────

def parse_request(raw):
    """Parse HTTP request → (method, path, query, headers, body)"""
    try:
        if "\r\n\r\n" in raw:
            header_part, body = raw.split("\r\n\r\n", 1)
        else:
            header_part, body = raw, ""

        lines = header_part.split("\r\n")
        parts = lines[0].split(" ")
        method = parts[0] if parts else "GET"
        full_path = parts[1] if len(parts) > 1 else "/"

        if "?" in full_path:
            path, query = full_path.split("?", 1)
        else:
            path, query = full_path, ""

        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        return method, path, query, headers, body
    except Exception:
        return "GET", "/", "", {}, ""


def build_response(status, content_type, body, extra_headers=""):
    """Build HTTP response bytes"""
    if isinstance(body, str):
        body = body.encode('utf-8')
    header = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: {content_type}; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Access-Control-Allow-Origin: *\r\n"
        f"Access-Control-Allow-Headers: Content-Type\r\n"
        f"{extra_headers}"
        f"\r\n"
    )
    return header.encode('utf-8') + body


def json_response(status, data, extra_headers=""):
    return build_response(status, "application/json",
                          json.dumps(data, ensure_ascii=False), extra_headers)


def send_http(ip, port, method, path, body_dict=None, raw_body=None,
              extra_headers=None):
    """
    Gửi HTTP request đến peer hoặc tracker.
    Trả về (ok: bool, response_dict hoặc response_bytes)
    """
    try:
        if raw_body is not None:
            payload = raw_body if isinstance(raw_body, bytes) else raw_body.encode('utf-8')
            content_type = "application/x-www-form-urlencoded"
        else:
            payload = json.dumps(body_dict or {}).encode('utf-8')
            content_type = "application/json"

        header_lines = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: {ip}:{port}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(payload)}\r\n"
        )
        if extra_headers:
            for k, v in extra_headers.items():
                header_lines += f"{k}: {v}\r\n"
        header_lines += "Connection: close\r\n\r\n"

        request = header_lines.encode('utf-8') + payload

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect((ip, int(port)))
        s.sendall(request)

        response = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            response += chunk
        s.close()

        if b"\r\n\r\n" in response:
            resp_body = response.split(b"\r\n\r\n", 1)[1]
            try:
                return True, json.loads(resp_body.decode('utf-8', errors='ignore'))
            except Exception:
                return True, resp_body
        return True, {}
    except Exception as e:
        return False, str(e)


def send_http_get(ip, port, path, extra_headers=None):
    """Gửi GET request, trả về (ok, response_dict)"""
    try:
        header_lines = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {ip}:{port}\r\n"
        )
        if extra_headers:
            for k, v in extra_headers.items():
                header_lines += f"{k}: {v}\r\n"
        header_lines += "Connection: close\r\n\r\n"

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect((ip, int(port)))
        s.sendall(header_lines.encode('utf-8'))

        response = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            response += chunk
        s.close()

        if b"\r\n\r\n" in response:
            resp_body = response.split(b"\r\n\r\n", 1)[1]
            try:
                return True, json.loads(resp_body.decode('utf-8', errors='ignore'))
            except Exception:
                return True, resp_body
        return True, {}
    except Exception as e:
        return False, str(e)


# ──────────────────────────────────────────────
# Tracker communication
# ──────────────────────────────────────────────

def register_with_tracker():
    """Đăng ký peer với tracker"""
    ok, _ = send_http(TRACKER_HOST, TRACKER_PORT, "POST", "/submit-info", {
        "ip": my_ip, "port": my_port, "user": current_user
    })
    if ok:
        print(f"[Peer] Đã đăng ký với tracker: {current_user} @ {my_ip}:{my_port}")
    else:
        print(f"[Peer] Không thể đăng ký tracker")


def unregister_from_tracker():
    """Hủy đăng ký với tracker"""
    send_http(TRACKER_HOST, TRACKER_PORT, "POST", "/remove-info", {"port": my_port})


def get_peers_from_tracker():
    """Lấy danh sách peers từ tracker, cập nhật known_peers"""
    ok, data = send_http_get(TRACKER_HOST, TRACKER_PORT, "/get-list")
    if ok and isinstance(data, dict) and "peers" in data:
        peers = data["peers"]
        with known_peers_lock:
            for p in peers:
                user = p.get("user", "")
                if user and user != current_user:
                    known_peers[user] = {"ip": p["ip"], "port": int(p["port"])}
        return peers
    return []


# ──────────────────────────────────────────────
# Tracker proxy — thay browser gọi tracker
# Tránh lỗi cookie bị lẫn giữa các user
# ──────────────────────────────────────────────

def proxy_get_tracker(path, extra_headers=None):
    """Proxy GET lên tracker với cookie của user hiện tại"""
    headers = {
        "Cookie": f"session_id=token_{current_user}; user={current_user}"
    }
    if extra_headers:
        headers.update(extra_headers)
    return send_http_get(TRACKER_HOST, TRACKER_PORT, path, headers)


def proxy_post_tracker(path, body_dict=None, raw_body=None):
    """Proxy POST lên tracker với cookie của user hiện tại"""
    headers = {
        "Cookie": f"session_id=token_{current_user}; user={current_user}"
    }
    return send_http(TRACKER_HOST, TRACKER_PORT, "POST", path,
                     body_dict=body_dict, raw_body=raw_body,
                     extra_headers=headers)


# ──────────────────────────────────────────────
# P2P messaging
# ──────────────────────────────────────────────

def broadcast(content):
    """Gửi tin đến tất cả peers qua HTTP POST /p2p/receive"""
    get_peers_from_tracker()
    with known_peers_lock:
        peers = dict(known_peers)
    sent = 0
    for user, info in peers.items():
        ok, _ = send_http(info["ip"], info["port"], "POST", "/p2p/receive", {
            "from_user": current_user,
            "from_port": my_port,
            "content": content,
            "timestamp": time.strftime("%H:%M:%S")
        })
        if ok:
            sent += 1
            print(f"[P2P] ✓ Gửi đến {user} @ {info['ip']}:{info['port']}")
        else:
            print(f"[P2P] ✗ Không thể gửi đến {user}")
    return sent


def send_to_user(to_user, content):
    """Gửi tin trực tiếp đến 1 user cụ thể"""
    with known_peers_lock:
        info = known_peers.get(to_user)

    # Chỉ hỏi tracker nếu chưa có cache — tránh timeout khi tracker tắt
    if not info:
        get_peers_from_tracker()
        with known_peers_lock:
            info = known_peers.get(to_user)

    if not info:
        return False, f"Không tìm thấy peer '{to_user}' trong cache"

    ok, _ = send_http(info["ip"], info["port"], "POST", "/p2p/receive", {
        "from_user": current_user,
        "from_port": my_port,
        "content": content,
        "timestamp": time.strftime("%H:%M:%S")
    })
    return ok, None


# ──────────────────────────────────────────────
# HTTP request handler
# ──────────────────────────────────────────────

def handle_request(method, path, query, headers, body):
    """
    Xử lý tất cả HTTP request từ browser và từ peer khác.
    """

    # ── OPTIONS preflight ──
    if method == "OPTIONS":
        return build_response("200 OK", "text/plain", "",
                              "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n")

    # ── Static files ──
    if path == "/" or path == "/login.html":
        data = _read_file(os.path.join(BASE_DIR, "www", "login.html"))
        if data:
            return build_response("200 OK", "text/html", data)

    if path == "/chat.html":
        data = _read_file(os.path.join(BASE_DIR, "www", "chat.html"))
        if data:
            return build_response("200 OK", "text/html", data)

    for prefix in ["/css/", "/js/", "/images/"]:
        if path.startswith(prefix):
            file_path = os.path.join(BASE_DIR, "static", path.lstrip("/"))
            data = _read_file(file_path)
            if data:
                ext = path.rsplit(".", 1)[-1]
                mime = {"css": "text/css", "js": "application/javascript",
                        "png": "image/png", "jpg": "image/jpeg",
                        "svg": "image/svg+xml"}.get(ext, "text/plain")
                return build_response("200 OK", mime, data)

    # ── Auth ──
    if path == "/login" and method == "POST":
        params = {}
        for pair in body.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                params[k.strip()] = unquote_plus(v.strip())

        username = params.get("username", "")
        password = params.get("password", "")

        if username in USER_DB and USER_DB[username] == password:
            if username != current_user:
                # Sai user — redirect về login với thông báo lỗi
                return build_response(
                    "302 Found", "text/html", "",
                    f"Location: /login.html?error=wrong_user\r\n"
                )
            # Set cookie + redirect sang chat.html
            cookie = (
                f"Set-Cookie: session_id=token_{username}; Path=/\r\n"
                f"Set-Cookie: user={username}; Path=/\r\n"
                f"Location: /chat.html\r\n"
            )
            return build_response("302 Found", "text/html", "",
                                  extra_headers=cookie)
        # Sai password — redirect về login
        return build_response(
            "302 Found", "text/html", "",
            "Location: /login.html?error=invalid\r\n"
        )

    if path == "/logout" and method == "GET":
        # Hủy đăng ký khỏi tracker khi user logout
        unregister_from_tracker()
        cookie = (
            "Set-Cookie: session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT\r\n"
            "Set-Cookie: user=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT\r\n"
        )
        return json_response("200 OK", {"status": "ok"}, extra_headers=cookie)

    # ── Peer info ──
    if path == "/whoami" and method == "GET":
        return json_response("200 OK", {
            "user": current_user, "ip": my_ip, "port": my_port
        })

    # ── Peers ──
    if path == "/get-peers" and method == "GET":
        peers = get_peers_from_tracker()
        if not peers:
            # Tracker không available — dùng cache local
            with known_peers_lock:
                peers = [{"user": u, "ip": v["ip"], "port": v["port"]}
                         for u, v in known_peers.items()]
        else:
            # Lưu tất cả peers vào known_peers ngay khi lấy được từ tracker
            with known_peers_lock:
                for p in peers:
                    user = p.get("user", "")
                    if user and user != current_user:
                        known_peers[user] = {"ip": p["ip"], "port": int(p["port"])}
        return json_response("200 OK", {"status": "ok", "peers": peers})

    # ── P2P receive — nhận tin từ peer khác ──
    if path == "/p2p/receive" and method == "POST":
        try:
            data = json.loads(body)
            from_user = data.get("from_user", "unknown")
            content = data.get("content", "")
            timestamp = data.get("timestamp", time.strftime("%H:%M:%S"))
            from_port = data.get("from_port")

            if content:
                msg = {"from": from_user, "content": content, "time": timestamp}
                with inbox_lock:
                    inbox.append(msg)
                    history.append(msg) 
                    save_history()
                print(f"[P2P] {from_user}: {content}")

                if from_user and from_port:
                    with known_peers_lock:
                        known_peers[from_user] = {
                            "ip": "127.0.0.1",
                            "port": int(from_port)
                        }

            return json_response("200 OK", {"status": "ok"})
        except Exception as e:
            return json_response("400 Bad Request", {"error": str(e)})

    # ── Poll — lấy tin mới (chỉ clear inbox, không xóa history) ──
    if path == "/poll" and method == "GET":
        with inbox_lock:
            msgs = list(inbox)
            inbox.clear()
        return json_response("200 OK", {"status": "ok", "messages": msgs})

    # ── History — lấy toàn bộ lịch sử P2P ──
    if path == "/p2p-history" and method == "GET":
        with inbox_lock:
            msgs = list(history)
        return json_response("200 OK", {"status": "ok", "messages": msgs})

    # ── Send ──
    if path == "/send" and method == "POST":
        try:
            data = json.loads(body)
            content = data.get("content", "").strip()
            if not content:
                return json_response("400 Bad Request", {"error": "Thiếu content"})
            sent = broadcast(content)
            return json_response("200 OK", {"status": "ok", "sent_to": sent})
        except Exception as e:
            return json_response("400 Bad Request", {"error": str(e)})

    if path == "/send-to" and method == "POST":
        try:
            data = json.loads(body)
            to_user = data.get("to_user", "")
            content = data.get("content", "").strip()
            if not to_user or not content:
                return json_response("400 Bad Request",
                                     {"error": "Thiếu to_user hoặc content"})
            ok, err = send_to_user(to_user, content)
            if ok:
                # Lưu tin gửi đi vào history
                msg = {
                    "from": current_user,
                    "to": to_user,
                    "content": content,
                    "time": time.strftime("%H:%M:%S")
                }
                with inbox_lock:
                    history.append(msg)
                save_history()
                return json_response("200 OK", {"status": "ok"})
            return json_response("404 Not Found", {"error": err})
        except Exception as e:
            return json_response("400 Bad Request", {"error": str(e)})

    if path == "/connect-peer" and method == "POST":
        try:
            data = json.loads(body)
            peer_ip = data.get("ip", "127.0.0.1")
            peer_port = int(data.get("port", 0))
            peer_user = data.get("user", "")
            if peer_user and peer_port:
                with known_peers_lock:
                    known_peers[peer_user] = {"ip": peer_ip, "port": peer_port}
                return json_response("200 OK", {"status": "ok"})
            return json_response("400 Bad Request", {"error": "Thiếu thông tin"})
        except Exception as e:
            return json_response("400 Bad Request", {"error": str(e)})

    # ── Proxy channel API lên tracker ──
    # Browser gọi peer local → peer gọi tracker với cookie đúng
    # Tránh lỗi cookie bị lẫn giữa các user cùng domain 127.0.0.1

    if path == "/get-channels" and method == "GET":
        ok, data = proxy_get_tracker("/get-channels")
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    if path == "/get_msgs" and method == "GET":
        full_path = f"/get_msgs?{query}" if query else "/get_msgs"
        token = headers.get("x-channel-token", "")
        extra = {"X-Channel-Token": token} if token else {}
        ok, data = proxy_get_tracker(full_path, extra)
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    if path == "/send_msg" and method == "POST":
        ok, data = proxy_post_tracker("/send_msg", raw_body=body)
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    if path == "/create-channel" and method == "POST":
        ok, data = proxy_post_tracker("/create-channel", raw_body=body)
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    if path == "/delete-channel" and method == "POST":
        ok, data = proxy_post_tracker("/delete-channel", raw_body=body)
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    if path == "/join-channel" and method == "POST":
        ok, data = proxy_post_tracker("/join-channel", raw_body=body)
        if ok:
            return json_response("200 OK", data)
        return json_response("503 Service Unavailable",
                             {"error": "Tracker không available"})

    return json_response("404 Not Found", {"error": "Not found"})


def _read_file(path):
    try:
        with open(path, 'rb') as f:
            return f.read()
    except Exception:
        return None


# ──────────────────────────────────────────────
# HTTP server
# ──────────────────────────────────────────────

def handle_connection(conn, addr):
    try:
        conn.settimeout(10)
        raw = b""
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            raw += chunk
            if b"\r\n\r\n" in raw:
                header_part = raw.split(b"\r\n\r\n")[0].decode('utf-8', errors='ignore')
                content_length = 0
                for line in header_part.split("\r\n"):
                    if line.lower().startswith("content-length:"):
                        content_length = int(line.split(":", 1)[1].strip())
                body_received = len(raw.split(b"\r\n\r\n", 1)[1])
                if body_received >= content_length:
                    break
        if not raw:
            return
        text = raw.decode('utf-8', errors='ignore')
        method, path, query, req_headers, body = parse_request(text)
        response = handle_request(method, path, query, req_headers, body)
        conn.sendall(response)
    except Exception:
        pass
    finally:
        conn.close()


def run_server(ip, port):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((ip, port))
    server.listen(50)
    print(f"[Peer] HTTP server: http://{ip}:{port}/login.html")
    while True:
        conn, addr = server.accept()
        t = threading.Thread(target=handle_connection, args=(conn, addr), daemon=True)
        t.start()


def auto_discover():
    while True:
        time.sleep(5)
        get_peers_from_tracker()


def heartbeat():
    """Gửi heartbeat lên tracker mỗi 10 giây để báo còn sống"""
    while True:
        time.sleep(10)
        send_http(TRACKER_HOST, TRACKER_PORT, "POST", "/heartbeat", {
            "port": my_port
        })


# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────

def main():
    global current_user, my_port, my_ip

    parser = argparse.ArgumentParser(description="P2P Peer Node")
    parser.add_argument('--user', type=str, required=True)
    parser.add_argument('--server-port', type=int, default=9001)
    parser.add_argument('--server-ip', type=str, default='127.0.0.1')
    args = parser.parse_args()

    current_user = args.user
    my_port = args.server_port
    my_ip = args.server_ip

    if current_user not in USER_DB:
        print(f"[Peer] Lỗi: user '{current_user}' không tồn tại trong USER_DB")
        sys.exit(1)

    print(f"[Peer] Khởi động: user={current_user} port={my_port}")
    load_history()
    register_with_tracker()

    t1 = threading.Thread(target=run_server, args=(my_ip, my_port), daemon=True)
    t1.start()

    time.sleep(0.5)
    get_peers_from_tracker()

    t2 = threading.Thread(target=auto_discover, daemon=True)
    t2.start()

    t3 = threading.Thread(target=heartbeat, daemon=True)
    t3.start()

    print(f"[Peer] Sẵn sàng! http://localhost:{my_port}/login.html")
    print("[Peer] Nhấn Ctrl+C để thoát\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[Peer] Đang thoát...")
        unregister_from_tracker()
        sys.exit(0)


if __name__ == '__main__':
    main()