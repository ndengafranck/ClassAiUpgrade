"""
Run this ONCE, locally, to get your GOOGLE_REFRESH_TOKEN.

Setup:
1. pip install google-auth-oauthlib   (only needed for this one-time script,
   not needed in production -- it's not in requirements.txt)
2. Fill in CLIENT_ID and CLIENT_SECRET below (from Google Cloud Console).
3. Run: python get_gmail_refresh_token.py
4. A browser window opens -- log in with your ClassAI Google account and
   click Allow.
5. The refresh token gets printed in your terminal. Copy it into your
   .env file as GOOGLE_REFRESH_TOKEN.

You only ever need to do this once -- the refresh token doesn't expire
under normal use (it only stops working if you revoke access, change the
account's password, or don't use it for 6+ months).
"""
import os

from google_auth_oauthlib.flow import InstalledAppFlow
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

client_config = {
    "installed": {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["http://localhost"],
    }
}

flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
creds = flow.run_local_server(port=0)

print("\n" + "=" * 60)
print("SUCCESS! Your refresh token is:\n")
print(creds.refresh_token)
print("\nCopy this into your .env file as GOOGLE_REFRESH_TOKEN")
print("=" * 60)
