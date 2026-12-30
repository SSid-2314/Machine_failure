import threading, time, webbrowser, urllib.request
import uvicorn


def open_browser():
    for _ in range(90):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1):
                pass
        except urllib.error.HTTPError:
            pass
        except OSError:
            time.sleep(0.5)
            continue
        webbrowser.open("http://127.0.0.1:8000")
        break


if __name__ == "__main__":
    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run("app:app", host="127.0.0.1", port=8000)
