import os
from dotenv import load_dotenv

load_dotenv()
DB_USER = os.environ.get("DB_USER", "homeserver_login_user")
DB_PASSWORD = os.environ["homeserver_login_password"]
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "homeserver_dev_login")
