import os
import tempfile

_temporary_db = tempfile.NamedTemporaryFile(prefix="crisissync-tests-", suffix=".db", delete=False)
_temporary_db.close()
os.environ["DATABASE_URL"] = "sqlite:///" + _temporary_db.name.replace("\\", "/")
os.environ["LOCAL_BACKUPS"] = "0"
os.environ["APP_ENV"] = "test"
