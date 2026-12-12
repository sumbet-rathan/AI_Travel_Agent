import os, tempfile
os.environ["MOCK_MODE"] = "1"
os.environ["APP_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["MAX_REQ_PER_HOUR"] = "1000"
