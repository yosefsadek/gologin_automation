import json
import threading
import time
from gologin import GoLogin
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


def log(msg):
    print(msg, flush=True)


PROFILE_ID = "6a3d4fa63e762afbd66be14b"
API_TOKEN = "__my_API"  # regenerate this — the old one was exposed in chat
TARGET_URL = "https://www.reddit.com/r/Egypt.json"
#TARGET_URL = "http://httpbin.org/ip"


PROXY_HOST = "my_link.a.pinggy.link"
PROXY_PORT = "14497"




# Chrome flags to fix the SOCKS5 and DNS routing
PROXY_FLAG = f"--proxy-server=socks5://{PROXY_HOST}:{PROXY_PORT}"
HOST_RESOLVER_FLAG = '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1'
PROXY_BYPASS_FLAG = '--proxy-bypass-list=<-loopback>'

gl = GoLogin({
    "token": API_TOKEN,
    "profile_id": PROFILE_ID,
    "extra_params": [
        PROXY_FLAG,
        HOST_RESOLVER_FLAG,
        PROXY_BYPASS_FLAG,
    ],
})

driver = None
browser_started = False
stop_heartbeat = threading.Event()


def heartbeat(label):
    start = time.time()
    while not stop_heartbeat.wait(5):
        elapsed = int(time.time() - start)
        log(f"    ...still waiting on {label} ({elapsed}s elapsed)")


def start_with_timeout(timeout_sec=60):
    """Runs gl.start() in a thread and kills it if it takes too long."""
    result = {"address": None, "error": None}
    
    def worker():
        try:
            result["address"] = gl.start()
        except Exception as e:
            result["error"] = e

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=timeout_sec)

    if t.is_alive():
        # If it's still running after 60 seconds, it's hung.
        raise TimeoutError(
            f"gl.start() hung for more than {timeout_sec} seconds. "
            "This means GoLogin's Python API is stuck trying to reach its cloud. "
            "\nFIX: 1) Open GoLogin dashboard and click 'Stop' on this profile. "
            "2) Edit the profile and set Proxy to 'No Proxy' (None)."
        )
    
    if result["error"]:
        raise result["error"]
        
    return result["address"]


raw_text = None
try:
    log("[1/6] Calling gl.start() (Timeout: 60s)...")
    hb = threading.Thread(target=heartbeat, args=("gl.start()",), daemon=True)
    hb.start()

    debugger_address = start_with_timeout(60)
    stop_heartbeat.set()
    hb.join()
    browser_started = True
    log(f"[1/6] Done. debugger_address = {debugger_address}")

    log("[2/6] Getting chromium version...")
    chromium_version = gl.get_chromium_version()
    log(f"[2/6] Done. chromium_version = {chromium_version}")

    log("[3/6] Installing matching chromedriver via webdriver_manager...")
    service = Service(ChromeDriverManager(driver_version=chromium_version).install())
    log("[3/6] Done.")

    log("[4/6] Attaching Selenium to the running browser...")
    chrome_options = webdriver.ChromeOptions()
    chrome_options.add_experimental_option("debuggerAddress", debugger_address)
    driver = webdriver.Chrome(service=service, options=chrome_options)
    log("[4/6] Done.")

    log(f"[5/6] Navigating to {TARGET_URL} via Chrome's native SOCKS5 client...")
    driver.get(TARGET_URL)

    WebDriverWait(driver, 30).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    log("[5/6] Page loaded.")

    log("[6/6] Extracting content...")
    try:
        raw_text = driver.find_element(By.TAG_NAME, "pre").text
    except Exception:
        raw_text = driver.find_element(By.TAG_NAME, "body").text

    if not raw_text or not raw_text.strip().startswith(("{", "[")):
        title = driver.title
        raise RuntimeError(
            f"Page did not return JSON. Title='{title}', first 500 chars: "
            f"{raw_text[:500]!r}"
        )

    data = json.loads(raw_text)
    children = data.get("data", {}).get("children", [])
    print(f"\nFetched {len(children)} posts from r/learn_arabic:\n")
    for c in children[:10]:
        d = c.get("data", {})
        print(f"  - {d.get('title','(no title)')}  (u/{d.get('author','?')})")
    if len(children) > 10:
        print(f"  ... and {len(children) - 10} more.")

except json.JSONDecodeError:
    print("Page loaded, but its content wasn't valid JSON. Raw content was:")
    print(raw_text)

except Exception as e:
    stop_heartbeat.set()
    log(f"ERROR: {e!r}")

finally:
    stop_heartbeat.set()
    if driver is not None:
        try:
            driver.quit()
        except Exception:
            pass
    if browser_started:
        try:
            gl.stop()
        except Exception:
            pass
