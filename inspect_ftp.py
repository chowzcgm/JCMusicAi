import os
from ftplib import FTP

FTP_HOST = os.environ.get("FTP_HOST", "your.ftp.server.com")
FTP_USER = os.environ.get("FTP_USER", "ftp_username")
FTP_PASS = os.environ.get("FTP_PASS", "ftp_password")

print("=== FTP Directory Inspector ===")
ftp = FTP(FTP_HOST)
try:
    ftp.login(FTP_USER, FTP_PASS)
    print("Logged in successfully.")
    print("Current remote directory (PWD):", ftp.pwd())
    print("\nListing root contents (NLST):")
    try:
        print(ftp.nlst())
    except Exception as e:
        print("NLST failed:", e)

    print("\nListing root detailed contents (DIR):")
    try:
        ftp.dir()
    except Exception as e:
        print("DIR failed:", e)

except Exception as e:
    print("Error:", e)
finally:
    ftp.quit()
