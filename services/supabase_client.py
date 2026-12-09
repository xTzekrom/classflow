from supabase import create_client, Client
from config import Config

supabase_admin: Client = create_client(Config.SUPABASE_URL, Config.SUPABASE_SERVICE_KEY)
supabase_auth: Client = create_client(Config.SUPABASE_URL, Config.SUPABASE_ANON_KEY)

def log_audit(institute_id: str, user_id: str, action: str, entity_type: str, entity_id: str = None, details: dict = None):
    try:
        supabase_admin.table("audit_logs").insert({
            "institute_id": institute_id,
            "user_id": user_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "details": details or {}
        }).execute()
    except Exception as e:
        print(f"[AUDIT ERROR]: {e}")
  
