import firebase_admin
from firebase_admin import credentials, firestore, auth
import os
import json

class FirebaseService:
    def __init__(self, cred_path):
        self.cred_path = cred_path
        self.cred_info = None
        if not firebase_admin._apps:
            if os.path.exists(cred_path):
                try:
                    with open(cred_path, "r", encoding="utf-8") as f:
                        self.cred_info = json.load(f)
                except Exception as e:
                    print(f"Warning: failed to read credentials json: {e}")
                cred = credentials.Certificate(cred_path)
                firebase_admin.initialize_app(cred)
            else:
                print(f"Warning: {cred_path} not found.")
        
        try:
            self.db = firestore.client()
        except:
            self.db = None

    def create_user(self, email, password, role, department=None):
        try:
            # Normalize role: remove spaces and lowercase
            role = role.replace(" ", "").lower()
            
            # 1. Create user in Firebase Auth
            user = auth.create_user(email=email, password=password)
            # 2. Set Custom Role Claim (embeds role in the token)
            # We also embed department in the token for faster access
            auth.set_custom_user_claims(user.uid, {'role': role, 'department': department})
            # 3. Mirror to Firestore for Admin listing
            if self.db:
                self.db.collection('users').document(user.uid).set({
                    'email': email,
                    'role': role,
                    'department': department,
                    'created_at': firestore.SERVER_TIMESTAMP
                })
            return user.uid
        except Exception as e:
            print(f"Error: {e}")
            return None

    def verify_token(self, id_token):
        """
        Verify a Firebase Auth ID token.

        Returns:
            (decoded_token, error_message)
            - decoded_token: dict when valid, else None
            - error_message: str when invalid, else None
        """
        try:
            # Primary path: verify + revocation check (requires service account OAuth to work).
            decoded_token = auth.verify_id_token(
                id_token,
                check_revoked=True,
                clock_skew_seconds=60,
            )
            return decoded_token, None
        except Exception as e:
            msg = str(e) or e.__class__.__name__

            # If the service account key is invalid/corrupted, revocation-check can fail with:
            # "invalid_grant: Invalid JWT Signature."
            # In that case, fall back to verifying WITHOUT revocation check so local login can work.
            if "invalid_grant" in msg and "Invalid JWT Signature" in msg:
                try:
                    decoded_token = auth.verify_id_token(
                        id_token,
                        check_revoked=False,
                        clock_skew_seconds=60,
                    )
                    warn = (
                        "Service account OAuth failed (invalid JWT signature), so revocation check "
                        "was skipped. Regenerate/download a fresh serviceAccountKey.json."
                    )
                    print(f"Token Verification Warning: {warn}")
                    return decoded_token, warn
                except Exception as e2:
                    msg2 = str(e2) or e2.__class__.__name__
                    print(f"Token Verification Error (fallback failed): {msg2}")
                    return None, msg2

            print(f"Token Verification Error: {msg}")
            return None, msg
            

    def add_student_data(self, data):
        if self.db:
            data['timestamp'] = firestore.SERVER_TIMESTAMP
            return self.db.collection('students').add(data)
        return None

    def get_student_history(self, email):
        """Fetch all performance records for a student, sorted by assessment date."""
        if self.db:
            # Query by email only to avoid composite index requirement
            docs = self.db.collection('students').where('email', '==', email).stream()
            history = []
            for doc in docs:
                data = doc.to_dict()
                history.append(data)
            
            # Sort in Python by assessment_date, fall back to timestamp
            history.sort(key=lambda x: x.get('assessment_date') or (x.get('timestamp').strftime('%Y-%m-%d') if hasattr(x.get('timestamp'), 'strftime') else '0000-00-00'))
            
            return history
        return []

    def get_all_users(self):
        if self.db:
            users_ref = self.db.collection('users')
            docs = users_ref.stream()
            users = []
            for doc in docs:
                user_data = doc.to_dict()
                user_data['uid'] = doc.id
                users.append(user_data)
            return users
        return []

    def update_user(self, uid, email=None, password=None, role=None, department=None):
        try:
            # Update Auth
            params = {}
            if email: params['email'] = email
            if password: params['password'] = password
            if params:
                auth.update_user(uid, **params)
            
            # Update Claims if role or department changed
            if role or department:
                # Fetch existing claims to preserve other data
                user = auth.get_user(uid)
                current_claims = user.custom_claims or {}
                if role: 
                    role = role.replace(" ", "").lower()
                    current_claims['role'] = role
                if department: current_claims['department'] = department
                auth.set_custom_user_claims(uid, current_claims)

            # Update Firestore
            if self.db:
                update_data = {}
                if email: update_data['email'] = email
                if role: update_data['role'] = role
                if department: update_data['department'] = department
                if update_data:
                    self.db.collection('users').document(uid).update(update_data)
            return True
        except Exception as e:
            print(f"Error updating user: {e}")
            return False

    def get_users_by_dept(self, department, role=None):
        try:
            if not self.db: return []
            query = self.db.collection('users').where('department', '==', department)
            if role:
                query = query.where('role', '==', role)
            
            docs = query.stream()
            users = []
            for doc in docs:
                data = doc.to_dict()
                data['uid'] = doc.id
                users.append(data)
            return users
        except Exception as e:
            print(f"Error fetching users by dept: {e}")
            return []

    def get_students_data_by_dept(self, department):
        try:
            if not self.db: return []
            # This requires student performance records to have a 'department' field
            # or we fetch all student emails in that dept and filter student_data
            dept_users = self.get_users_by_dept(department, role='student')
            student_emails = [u.get('email') for u in dept_users]
            
            if not student_emails: return []
            
            # Firestore 'in' query has a limit of 10, so we might need to batch 
            # or just fetch all and filter in memory for now given the small scale
            all_students = self.get_all_students_data()
            return [s for s in all_students if s.get('email') in student_emails]
        except Exception as e:
            print(f"Error fetching students data by dept: {e}")
            return []

    def delete_user(self, uid):
        try:
            auth.delete_user(uid)
            if self.db:
                self.db.collection('users').document(uid).delete()
            return True
        except Exception as e:
            print(f"Delete Error: {e}")
            return False

    def get_student_data(self, email):
        """Fetch latest performance record for a specific student."""
        if self.db:
            # Fetch all for this email and sort in Python to avoid Index error
            docs = self.db.collection('students').where('email', '==', email).stream()
            results = [doc.to_dict() for doc in docs]
            if not results:
                return None
            
            # Sort by assessment_date descending, fall back to timestamp
            results.sort(key=lambda x: x.get('assessment_date') or (x.get('timestamp').strftime('%Y-%m-%d') if hasattr(x.get('timestamp'), 'strftime') else '0000-00-00'), reverse=True)
            return results[0]
        return None

    def get_all_students_data(self):
        """Fetch all student performance records."""
        if self.db:
            docs = self.db.collection('students').stream()
            students = []
            for doc in docs:
                data = doc.to_dict()
                data['id'] = doc.id
                students.append(data)
            return students
        return []

    def update_student_data(self, doc_id, data):
        """Update a specific student performance record."""
        if self.db:
            try:
                self.db.collection('students').document(doc_id).update(data)
                return True
            except Exception as e:
                print(f"Update Student Error: {e}")
                return False
        return False

    def delete_student_data(self, doc_id):
        """Delete a specific student performance record."""
        if self.db:
            try:
                self.db.collection('students').document(doc_id).delete()
                return True
            except Exception as e:
                print(f"Delete Student Error: {e}")
                return False
        return False