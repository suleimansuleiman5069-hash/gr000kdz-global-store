DO $support_permissions$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.admin_role_permissions rp
    JOIN public.admin_roles r ON r.id = rp.role_id
    WHERE r.code = 'operations_admin' AND rp.permission_code = 'support.read'
  ) OR NOT EXISTS (
    SELECT 1 FROM public.admin_role_permissions rp
    JOIN public.admin_roles r ON r.id = rp.role_id
    WHERE r.code = 'operations_admin' AND rp.permission_code = 'support.manage'
  ) OR NOT EXISTS (
    SELECT 1 FROM public.admin_role_permissions rp
    JOIN public.admin_roles r ON r.id = rp.role_id
    WHERE r.code = 'operations_admin' AND rp.permission_code = 'notifications.read'
  ) THEN
    RAISE EXCEPTION 'Operations Admin support and notification permissions are incomplete';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.admin_role_permissions rp
    JOIN public.admin_roles r ON r.id = rp.role_id
    WHERE r.code = 'super_admin' AND rp.permission_code = 'support.manage'
  ) THEN
    RAISE EXCEPTION 'Super Admin support management permission is missing';
  END IF;
END;
$support_permissions$;
