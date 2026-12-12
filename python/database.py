import os
from dotenv import load_dotenv

load_dotenv()
DB_USER = "homeserver_login_user"
DB_PASSWORD = os.environ["homeserver_login_password"]
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "homeserver_dev_login"