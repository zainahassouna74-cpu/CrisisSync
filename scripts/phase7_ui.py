"""Run isolated Phase 7 browser smoke test against a temporary SQLite copy."""
import os, pathlib, shutil, socket, subprocess, sys, tempfile, threading, time
import uvicorn

sys.path.insert(0, os.getcwd())
with tempfile.TemporaryDirectory() as tmp:
    path = pathlib.Path(tmp) / "phase7.db"
    shutil.copy2("crisissync_demo_phase6b.db", path)
    os.environ.update(DATABASE_URL="sqlite:///" + path.as_posix(),
                      LOCAL_BACKUPS="0", APP_ENV="test")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    os.environ["port"] = str(sock.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config("backend.main:app", access_log=False, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        sys.exit(subprocess.run(["node", str(pathlib.Path(__file__).with_suffix(".cjs"))], timeout=60).returncode)
    finally:
        server.should_exit=True
        thread.join(5)
        from backend.database import engine
        engine.dispose()
