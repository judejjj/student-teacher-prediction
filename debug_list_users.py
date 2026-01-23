from services.firebase_service import FirebaseService
from firebase_admin import auth
import os

def list_users():
    cred_path = 'serviceAccountKey.json'
    fs = FirebaseService(cred_path)
    
    print("--- Firebase Auth Users ---")
    try:
        users = auth.list_users().iterate_all()
        for user in users:
            role = user.custom_claims.get('role') if user.custom_claims else 'None'
            print(f"Email: {user.email}, UID: {user.uid}, Role: {role}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == '__main__':
    list_users()
