import time_patch
from services.firebase_service import FirebaseService
import os

def test_firebase():
    # Load config-like behavior
    cred_path = 'serviceAccountKey.json'
    if not os.path.exists(cred_path):
        print(f"Error: {cred_path} not found.")
        return

    fs = FirebaseService(cred_path)
    if fs.db is None:
        print("Error: Could not initialize Firestore.")
        return

    print("Firebase connection successful.", flush=True)
    
    users = fs.get_all_users()
    print(f"Total users in Firestore: {len(users)}", flush=True)
    for u in users:
        print(f"- {u.get('email')} ({u.get('role')})")

    # Also list from Auth directly to see if there's a mismatch
    from firebase_admin import auth
    try:
        auth_users = auth.list_users().iterate_all()
        print("\nUsers in Firebase Auth:")
        for user in auth_users:
            print(f"- {user.email} (UID: {user.uid}, Claims: {user.custom_claims})")
    except Exception as e:
        print(f"Error listing auth users: {e}")

if __name__ == '__main__':
    test_firebase()
