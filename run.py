"""Start the harness.  python run.py relay | http | both

Env: SIMHOURS_RELAY_URL, SIMHOURS_RELAY_KEY (relay); PORT, FRONT_DOOR_SECRET, PUBLIC_URL (http);
LLM_BASE_URL, LLM_API_KEY, LLM_MODEL (ticket reading); KILL_SWITCH=1 refuses new orders.
"""
import asyncio, logging, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


def load_env(path=".env"):
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def stay_awake():
    """A sleeping Mac answers nothing: run 01a29104 lost most of its late answers to idle sleep on battery.
    caffeinate holds the Mac awake for as long as this process lives (-i idle, -m disk, -s on power)."""
    if sys.platform == "darwin" and os.environ.get("STAY_AWAKE", "1") != "0":
        import shutil, subprocess
        if shutil.which("caffeinate"):
            subprocess.Popen(["caffeinate", "-ims", "-w", str(os.getpid())])
            logging.getLogger("startup").info("keeping the Mac awake while the harness runs (caffeinate)")


async def main(mode):
    from harness.core import Factory
    data = os.path.abspath(os.environ.get("HARNESS_DATA") or os.environ.get("SIMHOURS_WORKDIR") or ROOT)
    os.makedirs(data, exist_ok=True)
    os.chdir(data)
    from harness import llm
    logging.getLogger("startup").info("model service: %s", {k: v for k, v in (await llm.configure()).items() if k != "key"})
    factory = Factory(data)
    jobs = []
    if mode in ("relay", "both"):
        from harness.relay import Relay
        url, key = os.environ["SIMHOURS_RELAY_URL"], os.environ["SIMHOURS_RELAY_KEY"]
        jobs.append(Relay(factory, url, key).run_forever())
    if mode in ("http", "both"):
        import uvicorn
        from harness.server import build
        cfg = uvicorn.Config(build(factory), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), log_level="info")
        jobs.append(uvicorn.Server(cfg).serve())
    await asyncio.gather(*jobs)


if __name__ == "__main__":
    load_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("harness.log")])
    stay_awake()
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "relay"))
