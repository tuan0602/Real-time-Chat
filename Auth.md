## Cơ chế 1 — Cookie-based Authentication
### Demo Cookie-based

**Bước 1** — Truy cập chat khi chưa login

```
Vào: http://localhost:2026/chat.html
→ Tự redirect về /login.html
```

> "Server kiểm tra không có cookie → trả 403 → browser
> redirect về trang login. Đây là access control cơ bản."

---

**Bước 2** — Login sai thông tin:
> "Thử đăng nhập sai."

```
Username: abc
Password: wrong
→ Hiện thông báo "Sai tài khoản hoặc mật khẩu"
```

---

**Bước 3** — Login đúng:
> "Đăng nhập đúng thông tin."

```
Username: nguyen
Password: 123456
→ Redirect sang http://localhost:9003/chat.html
```

> "Mở DevTools → Application → Cookies → thấy:"

```
session_id = token_nguyen
user       = nguyen
```

> "Server set 2 cookie này sau khi xác thực thành công.
> Browser lưu lại và tự gửi kèm mọi request tiếp theo."

---

**Bước 4** — Kiểm tra cookie trong Network tab:
> "Mở DevTools → Network → chọn bất kỳ request nào
> → Request Headers → thấy:"

```
Cookie: session_id=token_nguyen; user=nguyen
```

> "Browser tự động gửi cookie mà không cần code thêm
> phía client — đây là chuẩn RFC 6265."

---

## Cơ chế 2 — HTTP Basic Authentication (RFC 2617)
### Demo Basic Auth

**Bước 1** — Truy cập route protected:
> "Vào URL sau — đây là route được bảo vệ bằng Basic Auth."

```
http://localhost:2026/protected
```

> "Browser tự hiện popup 'Sign in' với realm AsynapRous —
> đây là hành vi chuẩn của RFC 2617, browser tự xử lý
> không cần code thêm phía client."

---

**Bước 2** — Nhập sai:
> "Nhập sai thông tin."

```
Username: abc
Password: wrong
→ Popup hiện lại — server trả 401
```

---

**Bước 3** — Nhập đúng:
> "Nhập đúng thông tin."

```
Username: admin
Password: 123456
→ Trả về JSON:
{
  "status": "ok",
  "user": "admin",
  "message": "Xin chào admin, truy cập thành công qua Basic Auth!"
}
```

---

**Bước 4** — Kiểm tra header trong DevTools:
> "Mở DevTools → Network → chọn request /protected
> → Request Headers → thấy:"

```
Authorization: Basic YWRtaW46MTIzNDU2
```

> "bmd1eWVuOjEyMzQ1Ng== là Base64 của nguyen:123456.
> Server decode ra → xác thực với db/users.json → 200 OK."

python -c "import base64; print(base64.b64decode('bmd1eWVuOjEyMzQ1Ng==').decode())"
---