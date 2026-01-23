import requests

BASE_URL = "http://127.0.0.1:5000"

def test_routes():
    print("Testing Restricted Routes...")
    
    # 1. Test /signup (should be removed or redirected)
    try:
        r = requests.get(f"{BASE_URL}/signup", allow_redirects=False)
        if r.status_code == 404:
            print("SUCCESS: /signup is 404 Not Found.")
        elif r.status_code == 302:
            print(f"INFO: /signup redirects to {r.headers.get('Location')}")
        else:
            print(f"WARNING: /signup returned status {r.status_code}")
    except Exception as e:
        print(f"Error testing /signup: {e}")

    # 2. Test /admin/add-user (should redirect to login if not logged in)
    try:
        r = requests.get(f"{BASE_URL}/admin/add-user", allow_redirects=False)
        if r.status_code == 302:
            print(f"SUCCESS: /admin/add-user redirects to {r.headers.get('Location')} (unauthorized)")
        else:
            print(f"WARNING: /admin/add-user returned status {r.status_code}")
    except Exception as e:
        print(f"Error testing /admin/add-user: {e}")

if __name__ == "__main__":
    test_routes()
