"""Fail-closed policy for company-scoped transaction operations."""
GLOBAL_ROLES=("tahap_5","super_admin")

def company_level(token_role,live_role,token_level,live_level,mapping_active,client_level):
    """Token and live permissions both cap access; client role 8/9 is read only."""
    firm=min(token_level,live_level)
    if firm<1:return 0
    if not (token_role in GLOBAL_ROLES and live_role in GLOBAL_ROLES):
        if not mapping_active or not isinstance(client_level,int) or not 1<=client_level<=9:return 0
    if live_role in GLOBAL_ROLES and token_role in GLOBAL_ROLES:return firm
    if client_level>=8:return min(firm,2)
    return min(firm,4 if client_level<=4 else 3)

def can_purge_source(promoted_count,asset_effects=False):
    """Never hard-delete an imported file that has generated transactions/history."""
    return promoted_count==0 and not asset_effects
