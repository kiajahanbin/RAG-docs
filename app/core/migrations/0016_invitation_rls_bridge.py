from django.db import migrations

SQL="""
CREATE FUNCTION danasand_invitation_lookup(token text)
RETURNS TABLE(id bigint,organization_id uuid,role_id bigint,email varchar)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public,pg_temp AS $$
 SELECT i.id,i.organization_id,i.role_id,i.email FROM core_invitation i
 JOIN core_organization o ON o.id=i.organization_id JOIN core_role r ON r.id=i.role_id
 WHERE i.digest=token AND i.accepted_at IS NULL AND i.expires_at>now()
 AND o.active AND r.organization_id=i.organization_id
$$;
CREATE FUNCTION danasand_invitation_accept(token text,recipient bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE inv core_invitation%ROWTYPE;
BEGIN
 IF recipient IS DISTINCT FROM danasand_user() THEN RETURN false; END IF;
 SELECT * INTO inv FROM core_invitation WHERE digest=token AND accepted_at IS NULL AND expires_at>now() FOR UPDATE;
 IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM auth_user WHERE id=recipient AND is_active AND lower(email)=lower(inv.email))
 OR NOT EXISTS(SELECT 1 FROM core_organization WHERE id=inv.organization_id AND active)
 OR NOT EXISTS(SELECT 1 FROM core_role WHERE id=inv.role_id AND organization_id=inv.organization_id)
 THEN RETURN false; END IF;
 INSERT INTO core_membership(organization_id,user_id,role_id,active,is_owner,clearance)
 VALUES(inv.organization_id,recipient,inv.role_id,true,false,0) ON CONFLICT(organization_id,user_id) DO NOTHING;
 UPDATE core_invitation SET accepted_at=now() WHERE id=inv.id;
 INSERT INTO core_auditevent(id,organization_id,actor_id,action,resource_id,created_at)
 VALUES(gen_random_uuid(),inv.organization_id,recipient,'invitation.accepted',inv.id::text,now());
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION danasand_invitation_lookup(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION danasand_invitation_accept(text,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION danasand_invitation_lookup(text) TO danasand_runtime;
GRANT EXECUTE ON FUNCTION danasand_invitation_accept(text,bigint) TO danasand_runtime;
REVOKE ALL ON FUNCTION danasand_platform(),danasand_scope(uuid),
 danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION danasand_platform(),danasand_scope(uuid),
 danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) TO danasand_runtime,danasand_worker;
"""
def install(apps,schema_editor):
    if schema_editor.connection.vendor=='postgresql':
        schema_editor.execute(SQL,params=None)
class Migration(migrations.Migration):
    dependencies=[('core','0015_chunkembedding')]
    operations=[migrations.RunPython(install,migrations.RunPython.noop)]
