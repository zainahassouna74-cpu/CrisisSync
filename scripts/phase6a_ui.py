"""Local browser smoke test for Phase 6A using a disposable demo snapshot."""
import os, pathlib, secrets, socket, sqlite3, subprocess, sys, tempfile, threading, time
import uvicorn

sys.path.insert(0, os.getcwd())
from backend.security import hash_secret

with tempfile.TemporaryDirectory() as tmp:
    path = pathlib.Path(tmp) / "test.db"
    os.environ.update(DATABASE_URL="sqlite:///" + path.as_posix(), LOCAL_BACKUPS="0", APP_ENV="test")
    src = sqlite3.connect("file:crisissync_demo_v2.db?mode=ro", uri=True)
    db = sqlite3.connect(path)
    src.backup(db)
    src.close()
    secret = secrets.token_hex(12)
    digest = hash_secret(secret)
    db.execute("update camps set access_code_hash=?", (digest,))
    db.execute("update users set password_hash=?", (digest,))
    for role in ("coordinator", "team"):
        os.environ[role] = db.execute(
            "select username from users where camp_id=2 and role=? order by id limit 1",
            (role,),
        ).fetchone()[0]
    db.commit()
    db.close()
    os.environ["trial"] = secret
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    os.environ["port"] = str(sock.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config("backend.main:app", access_log=False, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started
        sys.exit(subprocess.run(["node", str(pathlib.Path(__file__).with_suffix(".cjs"))], timeout=60).returncode)
    finally:
        server.should_exit = True
        thread.join(5)
        from backend.database import engine
        engine.dispose()
