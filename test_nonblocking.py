"""
test_nonblocking.py
~~~~~~~~~~~~~~~~~~~
Chứng minh non-blocking: request gửi SAU nhưng xử lý NHANH hơn
thì hoàn thành TRƯỚC — không bị block bởi request chậm gửi trước.

Kịch bản:
  T=0.0s  slow  gửi trước  (sleep 5s trong server)
  T=0.1s  fast1 gửi sau
  T=0.1s  fast2 gửi sau
  T=0.1s  fast3 gửi sau

Kết quả mong đợi (non-blocking):
  fast1, fast2, fast3 hoàn thành sau ~0.1s  ← TRƯỚC slow
  slow hoàn thành sau ~5s

Nếu blocking:
  fast1, fast2, fast3 phải chờ slow xong → hoàn thành sau ~5s
"""

import threading
import socket
import time

SERVER_HOST = '127.0.0.1'
SERVER_PORT = 2026
results = {}
lock = threading.Lock()

def send_request(name, method, path, body=""):
    """Gửi HTTP request thủ công qua socket và đo thời gian"""
    try:
        start = time.time()

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(15)
        s.connect((SERVER_HOST, SERVER_PORT))

        if body:
            payload = body.encode('utf-8')
            request = (
                f"{method} {path} HTTP/1.1\r\n"
                f"Host: {SERVER_HOST}:{SERVER_PORT}\r\n"
                f"Content-Type: application/x-www-form-urlencoded\r\n"
                f"Content-Length: {len(payload)}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode('utf-8') + payload
        else:
            request = (
                f"{method} {path} HTTP/1.1\r\n"
                f"Host: {SERVER_HOST}:{SERVER_PORT}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode('utf-8')

        s.sendall(request)

        response = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            response += chunk
        s.close()

        elapsed = time.time() - start
        status_line = response.split(b"\r\n")[0].decode('utf-8', errors='ignore')
        status = status_line.split(" ")[1] if " " in status_line else "?"

        with lock:
            results[name] = elapsed
            print(f"  [{name:6s}] hoàn thành sau {elapsed:.2f}s  (HTTP {status})")

    except Exception as e:
        with lock:
            print(f"  [{name:6s}] lỗi: {e}")


print()
print("=" * 55)
print("  TEST NON-BLOCKING HTTP SERVER")
print("=" * 55)
print()
print("  Kịch bản:")
print("  - [slow ] gửi TRƯỚC  → server sleep 5 giây")
print("  - [fast1] gửi SAU 0.2s")
print("  - [fast2] gửi SAU 0.2s")
print("  - [fast3] gửi SAU 0.2s")
print()
print("  Non-blocking: fast hoàn thành TRƯỚC slow ✅")
print("  Blocking    : fast phải chờ slow xong   ❌")
print()
print("  Kết quả:")

# Tạo threads
t_slow  = threading.Thread(target=send_request, args=("slow",  "GET", "/slow"))
t_fast1 = threading.Thread(target=send_request, args=("fast1", "GET", "/login.html"))
t_fast2 = threading.Thread(target=send_request, args=("fast2", "GET", "/login.html"))
t_fast3 = threading.Thread(target=send_request, args=("fast3", "GET", "/login.html"))

start_all = time.time()

# slow gửi trước
t_slow.start()

# fast gửi sau 0.2 giây
time.sleep(0.2)
t_fast1.start()
t_fast2.start()
t_fast3.start()

# Chờ tất cả
t_slow.join()
t_fast1.join()
t_fast2.join()
t_fast3.join()

total = time.time() - start_all

print()
print("=" * 55)

# Phân tích kết quả
fast_times = [results.get("fast1", 99), results.get("fast2", 99), results.get("fast3", 99)]
slow_time  = results.get("slow", 99)
avg_fast   = sum(fast_times) / len(fast_times)

print(f"  slow  hoàn thành sau: {slow_time:.2f}s")
print(f"  fast  hoàn thành sau: {avg_fast:.2f}s (trung bình)")
print()

if avg_fast < slow_time * 0.5:
    print("  ✅ NON-BLOCKING xác nhận!")
    print(f"     fast hoàn thành sau {avg_fast:.2f}s")
    print(f"     slow hoàn thành sau {slow_time:.2f}s")
    print(f"     fast KHÔNG bị block bởi slow dù slow gửi trước")
else:
    print("  ❌ Có thể đang BLOCKING")
    print(f"     fast mất {avg_fast:.2f}s — gần bằng slow ({slow_time:.2f}s)")

print("=" * 55)
print()