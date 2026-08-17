# app.py — PayrollPro entry point (PostgreSQL only, no SQLite)

from flask import Flask, g, send_from_directory
import os
import sys
from dotenv import load_dotenv

load_dotenv()

BASE_DIR      = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(BASE_DIR, "outputs")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

sys.path.insert(0, BASE_DIR)

app = Flask(__name__, template_folder=BASE_DIR)
app.url_map.strict_slashes = False

print("Starting PayrollPro …")


def register_module_routes(module_app):
    for rule in list(module_app.url_map.iter_rules()):
        if rule.endpoint == "static":
            continue
        opts = {
            attr: getattr(rule, attr)
            for attr in ("methods", "defaults", "strict_slashes")
            if getattr(rule, attr) is not None
        }
        view_func = module_app.view_functions[rule.endpoint]
        try:
            app.add_url_rule(rule.rule, rule.endpoint, view_func, **opts)
        except AssertionError:
            unique = f"{view_func.__module__}_{rule.endpoint}"
            try:
                app.add_url_rule(rule.rule, unique, view_func, **opts)
            except AssertionError:
                pass  # already registered


# Bootstrap
with app.app_context():
    from database import init_connection_pool, close_db as _close_db
    init_connection_pool()

    with app.test_request_context():
        from Modules import module_1_auth
        register_module_routes(module_1_auth.app)
        from Modules.module_1_auth import init_db, ensure_default_users

        modules_list = [
            "module_2_org",
            "module_3_master",
            "module_4_monthlques",
            "module_6_pfmode",
            "module_7_uploadattendance",
            "module_8_runpayroll",
            "module_9_download",
            "module_10_aduittail",
            "module_11_separation",   # Employee Separation / F&F Settlement
        ]

        for mod_name in modules_list:
            try:
                mod = __import__(f"Modules.{mod_name}", fromlist=[mod_name])
                if hasattr(mod, "app"):
                    register_module_routes(mod.app)
            except Exception as e:
                print(f"[WARN] Could not load {mod_name}: {e}")

        init_db()
        ensure_default_users()


@app.teardown_appcontext
def teardown_db(error):
    _close_db(error)


if __name__ == "__main__":
    print("\n=============================================")
    print("      PAYROLLPRO — PostgreSQL MODE           ")
    print("=============================================")
    print(f"  DB   : {os.getenv('DB_NAME','payrollpro')} @ {os.getenv('DB_HOST','localhost')}:{os.getenv('DB_PORT','5432')}")
    print(f"  URL  : http://127.0.0.1:5000")
    #print(f"  Login: username=admin  password=Admin@123!")
    print("=============================================\n")
    app.run(debug=True, port=5000, host="0.0.0.0")
