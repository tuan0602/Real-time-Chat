# Script Trình Bày — Hybrid Chat

## Chuẩn bị demo

> "Khởi động server và login 2 user."

```bash
python start_sampleapp.py
```

```
Tab 1: http://localhost:2026/login.html → login nguyen / 123456
Tab 2: http://localhost:2026/login.html → login tuan / password2026
```

> "Quan sát terminal — thấy 2 dòng Spawned:"

```
[SampleApp] Spawned start_peer.py cho nguyen @ port 9003
[SampleApp] Spawned start_peer.py cho tuan  @ port 9002
```

> "Mỗi user có 1 peer process riêng với port cố định.
> Port được gán theo thứ tự trong db/users.json —
> admin=9001, tuan=9002, nguyen=9003."

---

## Demo 1 — Channel Chat (Client-Server)

> "Demo đầu tiên là channel chat — phần client-server."

**Bước 1** — Gửi tin vào #general:
> "Tab nguyen gõ tin vào kênh #general rồi Enter."

```
Tab nguyen: "Xin chào mọi người" → Enter
→ Tab tuan: nhận tin sau ~3 giây ✅
```

> "Tin nhắn đi qua tracker — peer proxy API lên tracker
> với cookie của chính mình để tránh cookie bị lẫn giữa
> các user."

---

**Bước 2** — Tạo kênh mới:
> "Tab nguyen bấm dấu + để tạo kênh mới."

```
Tên kênh: nhom1 → Tạo
→ Cả 2 tab đều thấy #nhom1 trong sidebar ✅
```

---

**Bước 3** — Tạo kênh có password:
> "Tạo thêm kênh có bảo vệ bằng password."

```
Tên kênh: bimmat
Password: abc123 → Tạo
→ Sidebar hiện #bimmat 🔒
```

> "Tab tuan click vào #bimmat → hiện popup nhập password."

```
Nhập đúng abc123 → vào được ✅
Nhập sai        → báo lỗi  ✅
```

---

## Demo 2 — P2P Direct Chat

> "Demo thứ hai là P2P chat — giao tiếp trực tiếp giữa 2 peer."

**Bước 1** — Kết nối P2P:
> "Tab nguyen nhìn sidebar phần P2P Peers — thấy tuan :9002
> → bấm nút Chat."

```
→ Cửa sổ P2P mở ra
→ Hiện: "Đã kết nối P2P tới tuan @ 127.0.0.1:9002"
```

---

**Bước 2** — Gửi tin P2P:
> "Gõ tin nhắn trong cửa sổ P2P."

```
Tab nguyen: "Hello tuan!" → Enter
→ Tab tuan: nhận tin NGAY LẬP TỨC ✅
```

> "Khác với channel chat phải chờ ~3 giây polling,
> P2P trả về ngay vì tin đi thẳng từ peer này sang
> peer kia qua POST /p2p/receive."

---

**Bước 3** — Kiểm tra lịch sử được lưu:
> "Sau khi chat, kiểm tra file lịch sử."

```
db/p2p_history/nguyen.json → có tin gửi + nhận ✅
db/p2p_history/tuan.json   → có tin gửi + nhận ✅
```

---

## Demo 3 — Tracker tắt, P2P vẫn hoạt động

> "Demo quan trọng nhất — tắt tracker và P2P vẫn hoạt động."

**Bước 1** — Tắt tracker:
> "Ctrl+C terminal server."

```bash
Ctrl+C
```

---

**Bước 2** — Quan sát UI:
> "Nhìn vào chat.html."

```
Channel sidebar: "lỗi kết nối" ← phụ thuộc tracker, đúng thiết kế
P2P window:      vẫn còn mở ✅
```

---

**Bước 3** — Gửi P2P khi tracker đã tắt:
> "Tab nguyen gõ tin trong cửa sổ P2P."

```
"Tracker tắt rồi nhưng vẫn chat được!"
→ Tab tuan: nhận được ✅
```

> "P2P hoạt động hoàn toàn độc lập với tracker vì mỗi peer
> đã cache địa chỉ của nhau trong known_peers khi sidebar
> load danh sách peers. Tracker tắt thì dùng cache này
> gửi trực tiếp."

---

## Demo 4 — Lịch sử P2P bền vững

> "Demo thứ tư — lịch sử P2P được lưu bền vững."

**Bước 1** — Chat P2P:
```
nguyen → tuan: "Tin nhắn 1"
tuan → nguyen: "Tin nhắn 2"
```

**Bước 2** — Logout và login lại:
```
Tab nguyen: bấm logout
→ Login lại nguyen / 123456
→ Bấm Chat với tuan
→ Hiện "── Lịch sử (2 tin) ──"
→ "Tin nhắn 1" và "Tin nhắn 2" vẫn còn ✅
```

> "Mỗi tin nhắn được save ngay xuống file
> db/p2p_history/{user}.json — logout hay restart
> server vẫn giữ được lịch sử."

---

## Demo 5 — Peer offline tự biến khỏi sidebar

> "Demo cuối — peer offline tự biến khỏi sidebar."

**Bước 1** — Đóng tab tuan (không logout):
```
Đóng Tab 2 (tuan)
```

**Bước 2** — Chờ ~30 giây:
```
Tab nguyen: tuan tự biến mất khỏi sidebar ✅
```

> "Mỗi peer gửi heartbeat lên tracker mỗi 10 giây.
> Tracker xóa peer không heartbeat quá 30 giây.
> Đây là cơ chế phát hiện peer offline tự động."

---

## Tổng kết

> "Tóm lại về Hybrid Chat:"

| Tính năng | Hoạt động |
|---|---|
| Channel chat | ✅ Qua tracker |
| P2P direct chat | ✅ Trực tiếp giữa peers |
| Tracker tắt → P2P vẫn hoạt động | ✅ known_peers cache |
| Lịch sử P2P bền vững | ✅ Lưu file JSON |
| Peer offline tự biến mất | ✅ Heartbeat timeout |
| Cookie không bị lẫn | ✅ Peer proxy với cookie riêng |
| Port cố định theo user | ✅ get_user_port() |

> "Hybrid chat kết hợp ưu điểm của cả 2 mô hình — channel
> chat nhiều người qua tracker khi tracker còn sống, P2P
> chat trực tiếp không phụ thuộc tracker khi cần thiết."