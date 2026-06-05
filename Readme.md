# CO3094 — AsynapRous

> **Framework HTTP server non-blocking tự xây dựng bằng Python**, hỗ trợ ba mô hình xử lý đồng thời, xác thực Cookie/Basic Auth, ứng dụng chat hybrid kênh + P2P, và reverse proxy 

---

## Mục lục

- [Tổng quan](#tổng-quan)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Kiến trúc hệ thống](#kiến-trúc-hệ-thống)
- [Các mode Non-Blocking](#các-mode-non-blocking)
- [Tính năng](#tính-năng)
- [Khởi động nhanh](#khởi-động-nhanh)
- [Chạy các thành phần](#chạy-các-thành-phần)
- [Xác thực](#xác-thực)
- [Ứng dụng Chat Hybrid](#ứng-dụng-chat-hybrid)
- [Reverse Proxy](#reverse-proxy)
- [Tài khoản mặc định](#tài-khoản-mặc-định)

---

## Tổng quan

AsynapRous là một framework HTTP server nhẹ, được xây dựng hoàn toàn bằng thư viện chuẩn Python — `socket`, `threading`, và `select` — **không dùng asyncio, không có dependency ngoài**.

Framework hỗ trợ ba mô hình non-blocking và là nền tảng cho ứng dụng demo đầy đủ tính năng: xác thực người dùng, chat kênh nhóm, nhắn tin P2P trực tiếp, và reverse proxy có thể cấu hình.

---

## Cấu trúc thư mục

```
CO3094-asynaprous/
├── daemon/                  # Core framework
│   ├── asynaprous.py        # Router ứng dụng kiểu Flask
│   ├── backend.py           # TCP server + 3 mode non-blocking
│   ├── httpadapter.py       # Parse HTTP và điều hướng request
│   ├── request.py           # Đối tượng Request
│   ├── response.py          # Builder Response
│   ├── proxy.py             # Logic reverse proxy
│   └── dictionary.py        # CaseInsensitiveDict cho headers
├── apps/
│   └── sampleapp.py         # Ứng dụng demo (auth, chat, tracker)
├── db/
│   ├── users.json           # Thông tin tài khoản
│   ├── channels.json        # Tin nhắn kênh (lưu bền vững)
│   └── p2p_history/         # Lịch sử chat P2P theo từng user
├── static/                  # CSS, hình ảnh
├── www/                     # HTML frontend (login, chat)
├── config/
│   └── proxy.conf           # Cấu hình virtual host cho proxy
├── start_sampleapp.py       # Khởi động tracker + demo app (port 2026)
├── start_peer.py            # Khởi động một peer node
├── start_backend.py         # Khởi động backend server thuần
├── start_proxy.py           # Khởi động reverse proxy
└── test_nonblocking.py      # Kiểm tra tính non-blocking
```

---

## Kiến trúc hệ thống

Ứng dụng chat theo mô hình **tracker + peer**:

```
Browser (Tab 1 — nguyen)           Browser (Tab 2 — tuan)
        │                                   │
        ▼                                   ▼
 Peer :9003 (start_peer.py)        Peer :9002 (start_peer.py)
        │   ▲                              │   ▲
        │   │  P2P trực tiếp (POST /p2p/receive) │
        └───┴──────────────────────────────┘
        │
        ▼ Channel API (proxy kèm cookie riêng)
 Tracker :2026 (start_sampleapp.py)
        │
        └── db/channels.json  (bền vững)
            db/p2p_history/   (bền vững)
```

- **Tracker** (`start_sampleapp.py`, port `2026`): quản lý tin nhắn kênh, đăng ký peer, và dọn dẹp peer hết hạn heartbeat.
- **Peer** (`start_peer.py`): mỗi user đăng nhập sẽ spawn một peer process với port cố định; phục vụ giao diện browser, nhắn tin P2P, và proxy API kênh lên tracker.

---

## Các mode Non-Blocking

Ba mô hình xử lý đồng thời được cài đặt trong `daemon/backend.py`. Chuyển đổi bằng cách thay giá trị biến `mode_async`:

### Mode 1 — Threading
```python
mode_async = "threading"
```
Mỗi kết nối tạo một thread riêng. Đơn giản, các thread chạy song song độc lập.

### Mode 2 — Callback (event loop dùng select)
```python
mode_async = "callback"
```
Event loop đơn thread dùng `select.select()` để giám sát nhiều socket đồng thời. Khi socket có dữ liệu, một worker thread ngắn sẽ xử lý request, không chặn vòng lặp chính.

### Mode 3 — Coroutine (generator thuần, không asyncio)
```python
mode_async = "coroutine"   # mặc định
```
Event loop đơn thread điều khiển các **generator Python** như coroutine. Handler yield `('read', sock)` hoặc `('write', sock)` để nhường CPU; `select.select()` quyết định khi nào resume từng generator.

### Kiểm tra tính non-blocking

```bash
# Khởi động server, sau đó mở terminal khác:
python test_nonblocking.py
```

Test gửi một request chậm (`/slow`, server sleep 5 giây) rồi 0.2 giây sau gửi tiếp ba request nhanh (`/login.html`). Kết quả mong đợi khi non-blocking:

```
  [fast1] hoàn thành sau 0.05s   ← xong TRƯỚC slow
  [fast2] hoàn thành sau 0.06s
  [fast3] hoàn thành sau 0.06s
  [slow ] hoàn thành sau 5.01s

  ✅ NON-BLOCKING xác nhận!
```

---

## Tính năng

| Tính năng | Chi tiết |
|---|---|
| HTTP/1.1 server | Xây trên raw socket — không dùng `http.server` |
| 3 mô hình đồng thời | Threading / Callback / Coroutine |
| RESTful routing | Decorator `@app.route('/path', methods=['GET','POST'])` |
| Xác thực Cookie | Session cookie set khi login, kiểm tra mỗi request |
| HTTP Basic Auth | RFC 2617 — header `Authorization: Basic <base64>` |
| Chat kênh nhóm | Gửi/nhận qua tracker, polling mỗi ~3 giây |
| Chat P2P trực tiếp | Gửi thẳng giữa các peer, không cần tracker |
| Peer heartbeat | Tracker xóa peer im lặng quá 30 giây |
| Lịch sử bền vững | Chat P2P lưu vào `db/p2p_history/{user}.json` |
| Kênh có mật khẩu | Tạo kênh với tùy chọn bảo vệ bằng password |
| Reverse proxy | Định tuyến theo virtual host + load balancing round-robin |

---

## Khởi động nhanh

**Yêu cầu:** Python 3.11+, không cần cài thêm thư viện nào.

```bash
git clone <repo-url>
cd CO3094-asynaprous

# Khởi động toàn bộ demo (tracker + sample app trên port 2026)
python start_sampleapp.py
```

Mở `http://localhost:2026/login.html` trên trình duyệt và đăng nhập.

---

## Chạy các thành phần

### Demo đầy đủ (khuyến nghị)

```bash
python start_sampleapp.py
```

Khởi động tracker trên port `2026`. Khi user đăng nhập, peer process tương ứng được spawn tự động với port cố định (`admin=9001`, `tuan=9002`, `nguyen=9003`).

### Backend server thuần

```bash
python start_backend.py --server-port 9000
```

### Peer node (thủ công)

```bash
python start_peer.py --user tuan --server-port 9002
python start_peer.py --user nguyen --server-port 9003
```

### Reverse proxy

```bash
python start_proxy.py --server-port 8080
```

Cấu hình mapping virtual host trong `config/proxy.conf` trước khi chạy.

---

## Xác thực

### Cookie-based

1. `POST /login` với form fields `username` và `password`.
2. Đăng nhập thành công → server set hai cookie `session_id` và `user`.
3. Trình duyệt tự động gửi kèm cookie theo mọi request tiếp theo (RFC 6265).
4. Các route được bảo vệ (vd. `/chat.html`) trả `403` và redirect về `/login.html` nếu thiếu hoặc sai cookie.

### HTTP Basic Auth (RFC 2617)

Một số route (vd. `/protected`) yêu cầu header `Authorization: Basic <base64(user:pass)>`. Trình duyệt tự hiển thị popup đăng nhập mà không cần code phía client.

```bash
# Ví dụ — giải mã một Basic Auth header
python -c "import base64; print(base64.b64decode('dHVhbjoxMjM0NTY=').decode())"
# → tuan:123456
```

---

## Ứng dụng Chat Hybrid

Hệ thống chat kết hợp **chat kênh** (client–server qua tracker) và **chat P2P** (trực tiếp giữa các peer).

### Chat kênh nhóm

- Tin nhắn gửi vào kênh được lưu vào `db/channels.json` trên tracker.
- Tất cả peer poll tracker mỗi ~3 giây để lấy tin mới.
- Kênh có thể tạo với mật khẩu tùy chọn (icon 🔒 trong sidebar).

### Chat P2P trực tiếp

- Peer phát hiện nhau qua endpoint `/peers` của tracker khi load sidebar.
- Tin nhắn trực tiếp gửi qua `POST /p2p/receive` trên peer server của người nhận.
- **Độc lập với tracker**: nếu tracker tắt, các peer vẫn liên lạc được nhờ cache `known_peers` đã lưu trước đó.
- Lịch sử chat được lưu ngay xuống `db/p2p_history/{user}.json` — logout hay restart server vẫn giữ được.

### Vòng đời peer

| Sự kiện | Hành vi |
|---|---|
| Đăng nhập | Spawn peer process, đăng ký với tracker |
| Đang hoạt động | Gửi heartbeat mỗi 10 giây |
| Im lặng > 30 giây | Tracker xóa khỏi danh sách peer online |
| Đóng tab | Biến mất khỏi sidebar người dùng khác sau ~30 giây |

---

## Reverse Proxy

`start_proxy.py` đọc `config/proxy.conf` và điều hướng request dựa theo header `Host`:

```nginx
host "localhost:8080" {
    proxy_pass http://127.0.0.1:2026;
}

host "app2.local" {
    proxy_pass http://127.0.0.1:9002;
    proxy_pass http://127.0.0.1:9003;
    dist_policy round-robin
}
```

Nhiều `proxy_pass` trên cùng một host sẽ kích hoạt **load balancing round-robin** giữa các backend.

---

## Tài khoản mặc định

| Username | Password |
|---|---|
| admin | 123456 |
| tuan | 123456 |
| nguyen | 123456 |

Thông tin tài khoản lưu trong `db/users.json`, có thể chỉnh sửa trực tiếp.

---