from ftplib import FTP

FTP_HOST = "101.33.253.150"
FTP_USER = "jason"
FTP_PASS = "gyjk20240101"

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
