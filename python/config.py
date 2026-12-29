"""Central settings of the homeserver, read from environment variables (or the .env file)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Reads the .env file when running without Docker; in the container the values come from compose.yaml
load_dotenv()

PROJECT_DIR = Path(__file__).resolve().parent.parent
HTML_DIR = PROJECT_DIR / "html"

MEBIBYTE = 1024 * 1024

# Folder that holds one sub folder per chat (a Docker volume on the server)
MESSENGER_DIR = Path(os.environ.get("MESSENGER_DIR", PROJECT_DIR / "messenger_data"))

# Targets of the icons on the home page; empty = not configured yet
FILEBROWSER_URL = os.environ.get("FILEBROWSER_URL", "")
JELLYFIN_URL = os.environ.get("JELLYFIN_URL", "")
MAKEMKV_URL = os.environ.get("MAKEMKV_URL", "")

# Unix socket of the helper on the server (agent/homeserver_agent.py)
AGENT_SOCKET = os.environ.get("AGENT_SOCKET", "/run/homeserver-agent/agent.sock")

# Profile names that may use everything and change the rights (comma separated, case sensitive)
ADMIN_USERS = {name.strip() for name in (os.environ.get("ADMIN_USERS") or "admin,Nico").split(",")}

# Wrong passwords that are only rejected. The next wrong one destroys the chat.
MAX_REJECTED_PASSWORDS = 3


@dataclass(frozen=True)
class ChatLimits:
    """Size rules of one chat folder (chat text and shared files together)."""

    warn_bytes: int = 80 * MEBIBYTE
    max_bytes: int = 100 * MEBIBYTE
    # "cleanup" chats delete their oldest content until they are below this size
    cleanup_target_bytes: int = 50 * MEBIBYTE


DEFAULT_LIMITS = ChatLimits()
