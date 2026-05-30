import sys
import os
import importlib.util
import json
from datetime import datetime
from daemon import AsynapRous
from daemon.response import Response



app = AsynapRous()
# Đọc USER_DB từ file db/users.json
def load_users():
    users_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'db', 'users.json')
    try:
        with open(users_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

USER_DB = load_users()

# Port cố định cho từng user — không bao giờ thay đổi
def get_user_port(username):
    """Mỗi user có port cố định dựa theo thứ tự trong USER_DB"""
    users = list(USER_DB.keys())
    if username in users:
        return 9001 + users.index(username)
    return _find_free_port(9001 + len(users))


import base64

def check_basic_auth(request):
    """
    Kiểm tra HTTP Basic Authentication theo RFC 2617.

    Đọc header Authorization, giải mã Base64 và xác thực user/pass với USER_DB.

    :param request: Request object chứa headers.
    :rtype: str | None — trả về username nếu hợp lệ, None nếu thất bại.
    """
    auth_header = request.headers.get('authorization', '')
    if not auth_header.startswith('Basic '):
        return None
    try:
        decoded = base64.b64decode(auth_header[6:]).decode('utf-8')
        username, password = decoded.split(':', 1)
        if username in USER_DB and USER_DB[username] == password:
            return username
    except Exception:
        pass
    return None


# CHANNELS lưu trữ thông tin các kênh chat và tin nhắn, mỗi kênh có tên và danh sách tin nhắn
CHANNELS_FILE = "db/channels.json"

def load_channels():
    if os.path.exists(CHANNELS_FILE):
        with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"general": {"name": "general", "messages": []}}

def save_channels():
    with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
        json.dump(CHANNELS, f, ensure_ascii=False, indent=2)

CHANNELS = load_channels()

# Lưu trữ thông tin peers đăng ký với tracker
PEERS = {}

import threading, time as _time

def _cleanup_peers():
    """Xóa peers không heartbeat quá 30 giây"""
    while True:
        _time.sleep(15)
        now = _time.time()
        dead = [k for k, v in list(PEERS.items()) if now - v.get('last_seen', 0) > 30]
        for k in dead:
            print(f"[Tracker] Peer timeout: {PEERS[k].get('user')} @ port {k}")
            del PEERS[k]

threading.Thread(target=_cleanup_peers, daemon=True).start()

# Lưu process start_peer.py đã spawn {username: {process, port}}
peer_processes = {}


def _find_free_port(start=9001):
    """Tìm port HTTP trống bắt đầu từ start"""
    import socket
    port = start
    while True:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(('127.0.0.1', port))
            s.close()
            return port
        except OSError:
            port += 1
@app.route('/protected', methods=['GET'])
def protected_resource(request):
    """
    Route demo HTTP Basic Auth theo RFC 2617.

    - Nếu thiếu hoặc sai Authorization header → 401 + WWW-Authenticate.
    - Nếu đúng → 200 + thông tin user.

    Cách test:
        Lần 1: GET /protected  → 401, browser hiện popup nhập user/pass
        Lần 2: Nhập đúng       → 200 OK
    """
    resp = Response(request)
    username = check_basic_auth(request)

    if not username:
        # RFC 2617: trả về 401 kèm WWW-Authenticate để browser biết cần xác thực
        resp.status_code = 401
        resp.headers['WWW-Authenticate'] = 'Basic realm="AsynapRous"'
        return resp.build_response(
            request,
            envelop_content=json.dumps({"error": "Unauthorized — cần Basic Auth"})
        )

    print(f"[BasicAuth] Xác thực thành công: {username}")
    return resp.build_response(
        request,
        envelop_content=json.dumps({
            "status": "ok",
            "user": username,
            "message": f"Xin chào {username}, truy cập thành công qua Basic Auth!"
        })
    )


@app.route('/login', methods=['POST'])
def login(request):
    """
    Xử lý đăng nhập từ Form HTML.
    Nếu thành công → spawn start_peer.py cho user đó (nếu chưa chạy)
    → trả về peer_port để browser redirect sang http://localhost:{peer_port}/chat.html
    """
    global peer_processes
    resp = Response(request)

    # Parse form-urlencoded
    body = getattr(request, 'body', "") or ""
    if isinstance(body, bytes):
        body = body.decode(errors='ignore')

    params = {}
    for pair in body.split('&'):
        if '=' in pair:
            k, v = pair.split('=', 1)
            from urllib.parse import unquote_plus
            params[k.strip()] = unquote_plus(v.strip())

    username = params.get('username', '')
    password = params.get('password', '')

    if username in USER_DB and USER_DB[username] == password:
        print(f"[SampleApp] Xác thực thành công: {username}")

        # Tìm port HTTP trống cho peer nếu chưa có
        needs_spawn = (
            username not in peer_processes or
            peer_processes[username]['process'] is None or
            peer_processes[username]['process'].poll() is not None
        )
        if needs_spawn:
            # Port cố định theo user — không bao giờ thay đổi
            http_port = get_user_port(username)
            import subprocess, sys
            cmd = [
                sys.executable, 'start_peer.py',
                '--user', username,
                '--server-port', str(http_port)
            ]
            import platform
            if platform.system() == 'Windows':
                proc = subprocess.Popen(
                    cmd,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                )
            else:
                proc = subprocess.Popen(cmd, start_new_session=True)
            peer_processes[username] = {'process': proc, 'port': http_port}
            print(f"[SampleApp] Spawned start_peer.py cho {username} @ port {http_port}")

        peer_port = peer_processes[username]['port']
        resp.status_code = 200
        data = {
            "status": "success",
            "user": username,
            "peer_port": peer_port,
            "redirect": f"http://localhost:{peer_port}/chat.html"
        }
    else:
        print(f"[SampleApp] Đăng nhập thất bại: {username}")
        resp.status_code = 401
        data = {"status": "fail", "message": "Sai tài khoản hoặc mật khẩu"}

    resp.headers['Content-Type'] = 'application/json'
    return resp.build_response(request, envelop_content=json.dumps(data))

@app.route('/send_msg', methods=['POST'])
def send_message(request):
    resp = Response(request)
    username = request.cookies.get('user')
    if not username:
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Vui lòng login"}))
    try:
        body_data = json.loads(request.body)
        content = body_data.get("content")
        channel = body_data.get("channel", "general") 

        if channel not in CHANNELS:
            channel = "general"

        if content:
            new_msg = {
                "user": username,
                "content": content,
                "time": datetime.now().strftime("%H:%M:%S")
            }
            CHANNELS[channel]["messages"].append(new_msg)
            save_channels()
            print(f"[SampleApp] {username} gửi vào #{channel}: {content}")
            return resp.build_response(request, envelop_content=json.dumps({"status": "sent"}))
    except Exception as e:
        print(f"[SampleApp] Lỗi gửi tin: {e}")

    resp.status_code = 400
    return resp.build_response(request, envelop_content=json.dumps({"error": "Dữ liệu không hợp lệ"}))


@app.route('/get_msgs', methods=['GET'])
def get_messages(request):
    resp = Response(request)
    if not request.cookies.get('session_id'):
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Forbidden"}))

    channel = "general"
    path = getattr(request, 'full_path', request.path) or ""
    if "?" in path:
        query = path.split("?", 1)[1]
        for pair in query.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                if k == "channel":
                    channel = v

    if channel not in CHANNELS:
        channel = "general"

    # Kiểm tra nếu kênh có password thì phải join trước
    # Client gửi kèm header X-Channel-Token = password khi đã join
    ch_info = CHANNELS[channel]
    if ch_info.get("password"):
        token = request.headers.get("x-channel-token", "")
        if token != ch_info["password"]:
            resp.status_code = 403
            return resp.build_response(request, envelop_content=json.dumps({"error": "Cần join kênh trước"}))

    msgs = CHANNELS[channel]["messages"]
    data = {"status": "success", "messages": msgs}
    return resp.build_response(request, envelop_content=json.dumps(data))

@app.route("/echo", methods=["POST"])
def echo(request):
    """Hàm mẫu phản hồi dữ liệu"""
    resp = Response(request)
    try:
        message = json.loads(request.body)
        data = {"received": message}
        return resp.build_response(request, envelop_content=json.dumps(data))
    except:
        return resp.build_response(request, status_code=400, envelop_content=json.dumps({"error": "Invalid JSON"}))

@app.route('/hello', methods=['PUT'])
def hello(request):
    resp = Response(request)
    data = {"id": 1, "name": "Alice", "type": "Async Response"}
    return resp.build_response(request, envelop_content=json.dumps(data))

# Route demo non-blocking — sleep 5 giây để giả lập request chậm, nhưng server vẫn responsive được các request khác
@app.route('/slow', methods=['GET'])
def slow(request):
    print(f"[SLOW] Route hit! method={request.method} path={request.path}")
    import time
    time.sleep(2)
    resp = Response(request)
    return resp.build_response(
        request,
        envelop_content=json.dumps({"status": "slow done", "time": "5s"})
    )

# API quản lý peers đăng ký với tracker
@app.route('/submit-info', methods=['POST'])
def register_peer(request):
    """
    Tracker nhận đăng ký từ peer và lưu thông tin ip:port:user.
    Tracker KHÔNG tạo PeerNode — mỗi peer tự chạy server socket riêng
    trong process start_peer.py của họ.
    """
    resp = Response(request)
    try:
        data = json.loads(request.body)
        port = data.get('port')
        ip = data.get('ip', '127.0.0.1')
        user = data.get('user', 'anonymous')

        if port:
            # Xóa entry cũ của user nếu có (user đổi port)
            old_ports = [k for k, v in PEERS.items() if v['user'] == user]
            for old_port in old_ports:
                del PEERS[old_port]
                print(f"[Tracker] Xóa entry cũ của {user} @ port {old_port}")

            # Lưu thông tin peer — chỉ lưu, không tạo socket/PeerNode
            PEERS[str(port)] = {"ip": ip, "port": port, "user": user, "last_seen": __import__('time').time()}
            print(f"[Tracker] Peer đăng ký: {user} @ {ip}:{port}")

            return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))
    except Exception as e:
        print(f"[Tracker] Lỗi register: {e}")

    resp.status_code = 400
    return resp.build_response(request, envelop_content=json.dumps({"error": "invalid"}))

# API trả về danh sách peers online, có thể được gọi bởi peer để lấy thông tin các peer khác
@app.route('/get-list', methods=['GET'])
def get_peers(request):
    """Trả về danh sách peers online"""
    resp = Response(request)
    data = {"status": "success", "peers": list(PEERS.values())}
    return resp.build_response(request, envelop_content=json.dumps(data))


@app.route('/add-list', methods=['POST'])
def add_list(request):
    """Cập nhật hoặc thêm peer vào danh sách tracker"""
    resp = Response(request)
    try:
        data = json.loads(request.body)
        port = data.get('port')
        ip = data.get('ip', '127.0.0.1')
        user = data.get('user', 'anonymous')

        if not port:
            resp.status_code = 400
            return resp.build_response(request, envelop_content=json.dumps({"error": "Thiếu port"}))

        PEERS[port] = {"ip": ip, "port": port, "user": user}
        print(f"[Tracker] add-list: {user} @ {ip}:{port}")
        return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))
    except Exception as e:
        print(f"[Tracker] Lỗi add-list: {e}")
        resp.status_code = 400
        return resp.build_response(request, envelop_content=json.dumps({"error": "invalid"}))


@app.route('/remove-info', methods=['POST'])
def unregister_peer(request):
    """Peer hủy đăng ký — xóa tất cả entry của user này"""
    resp = Response(request)
    try:
        data = json.loads(request.body)
        port = data.get('port')
        user = data.get('user', '')

        # Xóa theo port
        if port:
            PEERS.pop(str(port), None)
            PEERS.pop(port, None)

        # Xóa tất cả entry còn lại của user
        if user:
            old_ports = [k for k, v in PEERS.items() if v['user'] == user]
            for old_port in old_ports:
                del PEERS[old_port]

        print(f"[Tracker] Peer rời: {user} @ port {port}")
    except Exception as e:
        print(f"[Tracker] Lỗi unregister: {e}")

    return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))

# Các API quản lý kênh chat
@app.route('/create-channel', methods=['POST'])
def create_channel(request):
    resp = Response(request)
    username = request.cookies.get('user')
    if not username:
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Forbidden"}))
    
    try:
        data = json.loads(request.body)
        channel_name = data.get('name', '').strip().lower()
        password = data.get('password', '').strip() 

        if not channel_name:
            resp.status_code = 400
            return resp.build_response(request, envelop_content=json.dumps({"error": "Tên kênh không hợp lệ"}))
        
        if channel_name in CHANNELS:
            resp.status_code = 400
            return resp.build_response(request, envelop_content=json.dumps({"error": "Kênh đã tồn tại"}))
        
        CHANNELS[channel_name] = {
            "name": channel_name,
            "messages": [],
            "password": password or None, 
            "owner": username
        }
        save_channels()
        print(f"[SampleApp] Tạo kênh mới: {channel_name} bởi {username} {'(có password)' if password else '(public)'}")
        return resp.build_response(request, envelop_content=json.dumps({
            "status": "ok",
            "channel": channel_name,
            "protected": bool(password)
        }))
    except Exception as e:
        print(f"[SampleApp] Lỗi tạo kênh: {e}")
        resp.status_code = 400
        return resp.build_response(request, envelop_content=json.dumps({"error": "invalid"}))

@app.route('/delete-channel', methods=['POST'])
def delete_channel(request):
    """Xóa kênh — chỉ owner mới được xóa, không thể xóa general"""
    resp = Response(request)
    username = request.cookies.get('user')
    if not username:
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Forbidden"}))

    try:
        data = json.loads(request.body)
        channel_name = data.get('name', '').strip().lower()

        if channel_name == 'general':
            resp.status_code = 400
            return resp.build_response(request, envelop_content=json.dumps({"error": "Không thể xóa kênh general"}))

        if channel_name not in CHANNELS:
            resp.status_code = 404
            return resp.build_response(request, envelop_content=json.dumps({"error": "Kênh không tồn tại"}))

        if CHANNELS[channel_name].get('owner') != username:
            resp.status_code = 403
            return resp.build_response(request, envelop_content=json.dumps({"error": "Chỉ người tạo mới được xóa kênh"}))

        del CHANNELS[channel_name]
        save_channels()
        print(f"[SampleApp] {username} đã xóa kênh #{channel_name}")
        return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))

    except Exception as e:
        print(f"[SampleApp] Lỗi xóa kênh: {e}")
        resp.status_code = 400
        return resp.build_response(request, envelop_content=json.dumps({"error": "invalid"}))


# API cho phép người dùng join kênh, nếu kênh có password thì phải cung cấp đúng password mới được phép join
@app.route('/join-channel', methods=['POST'])
def join_channel(request):
    """Kiểm tra password để join kênh"""
    resp = Response(request)
    username = request.cookies.get('user')
    if not username:
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Forbidden"}))

    try:
        data = json.loads(request.body)
        channel_name = data.get('name', '').strip().lower()
        password = data.get('password', '').strip()

        if channel_name not in CHANNELS:
            resp.status_code = 404
            return resp.build_response(request, envelop_content=json.dumps({"error": "Kênh không tồn tại"}))

        channel = CHANNELS[channel_name]

        # Nếu kênh có password thì kiểm tra
        if channel.get('password'):
            if password != channel['password']:
                resp.status_code = 401
                return resp.build_response(request, envelop_content=json.dumps({"error": "Sai mật khẩu"}))

        print(f"[SampleApp] {username} đã join kênh #{channel_name}")
        return resp.build_response(request, envelop_content=json.dumps({
            "status": "ok",
            "channel": channel_name
        }))
    except Exception as e:
        print(f"[SampleApp] Lỗi join kênh: {e}")
        resp.status_code = 400
        return resp.build_response(request, envelop_content=json.dumps({"error": "invalid"}))
    
# API trả về danh sách kênh chat, có thể được gọi bởi peer để hiển thị các kênh có sẵn
@app.route('/get-channels', methods=['GET'])
def get_channels(request):
    """Trả về danh sách kênh"""
    resp = Response(request)
    if not request.cookies.get('session_id'):
        resp.status_code = 403
        return resp.build_response(request, envelop_content=json.dumps({"error": "Forbidden"}))
    
    # Trả về thêm channels_info để client biết kênh nào có password
    channels_info = {
        name: {
            "protected": bool(info.get("password")),
            "owner": info.get("owner", "")
        }
        for name, info in CHANNELS.items()
    }
    data = {
        "status": "success",
        "channels": list(CHANNELS.keys()),
        "channels_info": channels_info
    }
    return resp.build_response(request, envelop_content=json.dumps(data))

# Các API quản lý peer qua tracker 
@app.route('/peer-logout', methods=['POST'])
def peer_logout(request):
    """Khi user logout → kill peer process để login lại được"""
    global peer_processes
    resp = Response(request)
    try:
        data = json.loads(request.body)
        username = data.get('user', '')
        if username and username in peer_processes:
            try:
                proc = peer_processes[username]['process']
                proc.terminate()
                proc.wait(timeout=3)  # Đợi process chết hẳn để giải phóng port
            except Exception:
                pass
            # Giữ lại port để reuse khi login lại
            saved_port = peer_processes[username]['port']
            peer_processes[username] = {'process': None, 'port': saved_port}
            print(f"[SampleApp] Killed peer process của {username}, giữ lại port {saved_port}")
    except Exception as e:
        print(f"[SampleApp] Lỗi peer-logout: {e}")
    return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))


@app.route('/heartbeat', methods=['POST'])
def heartbeat(request):
    """Peer gửi heartbeat để báo còn sống"""
    resp = Response(request)
    try:
        data = json.loads(request.body)
        port = str(data.get('port', ''))
        if port in PEERS:
            PEERS[port]['last_seen'] = __import__('time').time()
    except Exception:
        pass
    return resp.build_response(request, envelop_content=json.dumps({"status": "ok"}))


@app.route('/get-peer-port', methods=['GET'])
def get_peer_port(request):
    """Trả về peer port của user hiện tại để browser redirect"""
    resp = Response(request)
    username = request.cookies.get('user', '')
    if not username or username not in peer_processes:
        resp.status_code = 404
        return resp.build_response(request, envelop_content=json.dumps({"error": "Chưa có peer"}))
    proc_info = peer_processes[username]
    if proc_info['process'] is None or proc_info['process'].poll() is not None:
        resp.status_code = 404
        return resp.build_response(request, envelop_content=json.dumps({"error": "Peer đã dừng"}))
    return resp.build_response(request, envelop_content=json.dumps({
        "status": "ok",
        "peer_port": proc_info['port'],
        "redirect": f"http://localhost:{proc_info['port']}/chat.html"
    }))


def create_sampleapp(ip, port):
    app.prepare_address(ip, port)
    app.run()