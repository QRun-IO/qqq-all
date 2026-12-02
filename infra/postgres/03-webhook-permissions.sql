-- Add the webhook qbit's permissions and the scheduler tables to the demo OIDC roles.
-- Runs after C6's 02-auth-and-roles.sql during PostgreSQL initialization.
-- qbit-webhooks 1.x guards its tables, processes and app with webhooks.view / manage / admin.
INSERT INTO permission (name, object_type, object_label)
SELECT table_name || '.' || action, 'table', table_name
FROM (VALUES
   ('scheduledJob'), ('scheduledJobParameter')
) AS tables(table_name)
CROSS JOIN (VALUES ('read'), ('insert'), ('edit'), ('delete')) AS actions(action)
ON CONFLICT (name) DO NOTHING;

INSERT INTO permission (name, object_type, object_label)
VALUES
   ('webhooks.hasAccess', 'app', 'Webhooks'),
   ('webhooks.view', 'app', 'Webhooks (view)'),
   ('webhooks.manage', 'app', 'Webhooks (manage endpoints and subscriptions)'),
   ('webhooks.admin', 'app', 'Webhooks (signing secrets and internal targets)')
ON CONFLICT (name) DO NOTHING;

INSERT INTO role_permission_int (role_id, permission_id)
SELECT role.id, permission.id
FROM role CROSS JOIN permission
WHERE (role.name = 'admin'
      AND (permission.name LIKE 'webhooks.%'
         OR permission.name LIKE 'scheduledJob.%'
         OR permission.name LIKE 'scheduledJobParameter.%'))
   OR (role.name = 'viewer'
      AND (permission.name IN ('webhooks.hasAccess', 'webhooks.view')
         OR permission.name IN ('scheduledJob.read', 'scheduledJobParameter.read')))
ON CONFLICT (role_id, permission_id) DO NOTHING;
