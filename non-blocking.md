## Demo Threading Mode

> "Mode đầu tiên là Threading. Mỗi request tạo 1 thread riêng,
> các thread chạy song song độc lập nhau."

# daemon/backend.py
mode_async = "threading"

```bash
python start_sampleapp.py   
python test_nonblocking.py  
```
## Demo Callback Mode

> "Mode thứ hai là Callback — dùng select.select() để monitor
> nhiều socket cùng lúc trên 1 thread duy nhất."

# daemon/backend.py
mode_async = "callback"


> "Đổi mode, restart server, chạy lại test:"

```bash
python test_nonblocking.py
```

## Demo Coroutine Mode

> "Mode thứ ba là Coroutine — dùng Python generator với yield để
> handler tự nguyện nhường CPU giữa chừng."

```python
# daemon/backend.py
mode_async = "coroutine"

```
> "Đổi mode, restart server, chạy lại test:"

```bash
python test_nonblocking.py
```
