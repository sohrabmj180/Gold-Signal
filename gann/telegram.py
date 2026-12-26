"""Gann Telegram sender.  SHADOW mode NEVER touches the public channel.
  * live (module enabled, MODE 'live', every item of APPROVED True) -> the channel TG_CHAT_ID
  * shadow, and a private test chat TG_TEST_CHAT_ID exists that is DIFFERENT from the channel -> that test chat only
  * anything else -> nothing is sent.   Failures never raise; the token never appears in a message."""
import os
import requests
from . import config as K

def destination():
    tok, chan, test = os.getenv("TG_TOKEN"), os.getenv("TG_CHAT_ID"), os.getenv("TG_TEST_CHAT_ID")
    if not tok:
        return None
    if K.live_allowed():
        return chan or None
    if K.get("MODE") == "shadow" and test and test != chan:
        return test
    return None

def send(png_path, caption, reply_to=None, post=requests.post):
    """Sends a picture with a caption (optionally as a reply). Returns the message id or None."""
    dest = destination()
    if dest is None:
        return None
    data = {"chat_id": dest, "caption": caption[:1000]}
    if reply_to:
        data["reply_to_message_id"] = reply_to
    try:
        with open(png_path, "rb") as f:
            r = post(f"https://api.telegram.org/bot{os.getenv('TG_TOKEN')}/sendPhoto", data=data, files={"photo": f}, timeout=30)
        j = r.json()
        return j["result"]["message_id"] if j.get("ok") else None
    except Exception:
        return None
