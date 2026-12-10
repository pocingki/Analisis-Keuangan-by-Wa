"""Ambil refresh token Google sekali saja, dijalankan di PC (butuh browser).

1. Di Google Cloud Console: aktifkan Google Drive API dan Google Sheets API,
   buat OAuth Client ID jenis "Desktop app", unduh JSON-nya sebagai client_secret.json.
2. pip install google-auth-oauthlib
3. python scripts/google_token.py client_secret.json
4. Login dengan akun Google developer, lalu salin GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET,
   dan GOOGLE_REFRESH_TOKEN yang dicetak ke file .env.
"""

import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets"]


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
    flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
    cred = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    info = json.load(open(path))["installed"]
    print(f"GOOGLE_CLIENT_ID={info['client_id']}")
    print(f"GOOGLE_CLIENT_SECRET={info['client_secret']}")
    print(f"GOOGLE_REFRESH_TOKEN={cred.refresh_token}")


if __name__ == "__main__":
    main()
