import base64
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]


def main():
    flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
    creds = flow.run_local_server(port=0)

    with open("token.json", "w") as f:
        f.write(creds.to_json())

    b64 = base64.b64encode(creds.to_json().encode()).decode()

    print("\n✅ token.json saved locally")
    print("\n📋 Copy this to Railway env var GOOGLE_TOKEN_B64:\n")
    print(b64)
    print()


if __name__ == "__main__":
    main()
