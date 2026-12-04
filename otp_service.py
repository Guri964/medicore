import random
import string
import hashlib
import os
from datetime import datetime, timedelta
from database.db_setup import get_db_connection

def generate_secure_otp(length=6):
    """Generates a cryptographically secure random string of digits."""
    import secrets
    return ''.join(secrets.choice(string.digits) for _ in range(length))

def hash_otp(otp):
    """Hashes the OTP using SHA-256 for secure storage."""
    # Using SHA-256 is sufficient here as OTPs are short-lived and random
    return hashlib.sha256(otp.encode('utf-8')).hexdigest()

def create_and_store_otp(user_id, expiration_minutes=10):
    """Generates an OTP, hashes it, stores it in the DB, and returns the plaintext OTP."""
    plaintext_otp = generate_secure_otp()
    hashed_otp = hash_otp(plaintext_otp)
    
    expires_at = datetime.now() + timedelta(minutes=expiration_minutes)
    
    conn = get_db_connection()
    try:
        # Invalidate any previously active OTPs for this user to ensure only the latest is valid
        conn.execute('''
            UPDATE user_otps 
            SET used = 1 
            WHERE user_id = ? AND used = 0
        ''', (user_id,))
        
        # Insert the new OTP hash
        conn.execute('''
            INSERT INTO user_otps (user_id, otp_hash, expires_at, used)
            VALUES (?, ?, ?, 0)
        ''', (user_id, hashed_otp, expires_at))
        conn.commit()
        return plaintext_otp
    except Exception as e:
        print(f"Error storing OTP: {e}")
        return None
    finally:
        conn.close()

def verify_otp(user_id, provided_otp):
    """
    Verifies the provided OTP against the stored hash in the database.
    Checks for validity, expiration, and if it's already used.
    """
    hashed_provided_otp = hash_otp(provided_otp)
    
    conn = get_db_connection()
    try:
        # Find the most recent, unused OTP for this user
        otp_record = conn.execute('''
            SELECT id, otp_hash, expires_at 
            FROM user_otps 
            WHERE user_id = ? AND used = 0
            ORDER BY created_at DESC LIMIT 1
        ''', (user_id,)).fetchone()
        
        if not otp_record:
            return False, "No valid OTP found."
            
        # Check expiration
        expires_at = datetime.strptime(otp_record['expires_at'], '%Y-%m-%d %H:%M:%S.%f')
        if datetime.now() > expires_at:
            # Mark as used (expired)
            conn.execute('UPDATE user_otps SET used = 1 WHERE id = ?', (otp_record['id'],))
            conn.commit()
            return False, "OTP has expired."
            
        # Verify hash
        if otp_record['otp_hash'] == hashed_provided_otp:
            # Success! Mark as used.
            conn.execute('UPDATE user_otps SET used = 1 WHERE id = ?', (otp_record['id'],))
            conn.commit()
            return True, "OTP verified successfully."
        else:
            return False, "Invalid OTP."
            
    except Exception as e:
        print(f"Error verifying OTP: {e}")
        return False, "Internal error during verification."
    finally:
        conn.close()