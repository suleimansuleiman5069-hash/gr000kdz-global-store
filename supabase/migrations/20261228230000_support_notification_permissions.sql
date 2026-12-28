-- Least-privilege support and notification permissions for Admin Bot.
BEGIN;
INSERT INTO public.admin_permissions (code, description)
VALUES
  ('support.read', 'Read customer support tickets and message history'),
  ('support.manage', 'Reply to, assign, prioritize, and close support tickets'),
  ('notifications.read', 'Read notification delivery status and history')
ON CONFLICT (code) DO NOTHING;

INSERT INTO public.admin_role_permissions (role_id, permission_code)
SELECT r.id, p.code
FROM public.admin_roles r
CROSS JOIN public.admin_permissions p
WHERE r.code IN ('super_admin', 'operations_admin')
  AND p.code IN ('support.read', 'support.manage', 'notifications.read')
ON CONFLICT (role_id, permission_code) DO NOTHING;
COMMIT;
