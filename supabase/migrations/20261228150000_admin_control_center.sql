-- GR000KdZ Admin Control Center schema. Apply after gr000kdz_app exists.
BEGIN;

CREATE TABLE public.admin_roles (
  id uuid PRIMARY KEY,
  code varchar(48) NOT NULL UNIQUE,
  name varchar(96) NOT NULL,
  description text NOT NULL DEFAULT '',
  is_system boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.admin_permissions (
  code varchar(96) PRIMARY KEY,
  description text NOT NULL
);
CREATE TABLE public.admin_role_permissions (
  role_id uuid NOT NULL REFERENCES public.admin_roles(id) ON DELETE CASCADE,
  permission_code varchar(96) NOT NULL REFERENCES public.admin_permissions(code) ON DELETE CASCADE,
  PRIMARY KEY (role_id, permission_code)
);
CREATE INDEX ix_admin_role_permissions_permission ON public.admin_role_permissions(permission_code);

CREATE TABLE public.admin_users (
  id uuid PRIMARY KEY,
  telegram_user_id bigint NOT NULL UNIQUE,
  display_name varchar(128),
  password_hash varchar(255),
  mfa_secret_ciphertext text,
  mfa_enabled boolean NOT NULL DEFAULT false,
  status varchar(16) NOT NULL DEFAULT 'invited',
  created_by uuid REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  last_login_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT admin_users_status_ck CHECK (status IN ('invited','active','suspended','revoked'))
);
CREATE INDEX ix_admin_users_status_created ON public.admin_users(status, created_at);

CREATE TABLE public.admin_user_roles (
  user_id uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE CASCADE,
  role_id uuid NOT NULL REFERENCES public.admin_roles(id) ON DELETE RESTRICT,
  granted_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_id)
);
CREATE TABLE public.admin_user_permission_overrides (
  user_id uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE CASCADE,
  permission_code varchar(96) NOT NULL REFERENCES public.admin_permissions(code) ON DELETE CASCADE,
  effect varchar(8) NOT NULL CHECK (effect IN ('allow','deny')),
  granted_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, permission_code)
);

CREATE TABLE public.admin_user_attributes (
  user_id uuid PRIMARY KEY REFERENCES public.admin_users(id) ON DELETE CASCADE,
  attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.admin_sessions (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE CASCADE,
  token_hash varchar(64) NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz
);
CREATE INDEX ix_admin_sessions_user_expiry ON public.admin_sessions(user_id, expires_at);

CREATE TABLE public.admin_invitations (
  id uuid PRIMARY KEY,
  telegram_user_id bigint NOT NULL,
  role_id uuid NOT NULL REFERENCES public.admin_roles(id) ON DELETE RESTRICT,
  token_hash varchar(64) NOT NULL UNIQUE,
  invited_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  status varchar(16) NOT NULL DEFAULT 'pending',
  expires_at timestamptz NOT NULL,
  accepted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT admin_invitations_status_ck CHECK (status IN ('pending','accepted','revoked','expired'))
);
CREATE INDEX ix_admin_invitations_telegram_status ON public.admin_invitations(telegram_user_id, status);

CREATE TABLE public.admin_approval_requests (
  id uuid PRIMARY KEY,
  action_code varchar(96) NOT NULL,
  resource_type varchar(96) NOT NULL,
  resource_id varchar(128),
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  payload_hash varchar(64) NOT NULL,
  requested_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  required_approvals integer NOT NULL DEFAULT 2,
  status varchar(16) NOT NULL DEFAULT 'pending',
  expires_at timestamptz NOT NULL,
  executed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT admin_approval_status_ck CHECK (status IN ('pending','approved','rejected','expired','cancelled','executed','failed')),
  CONSTRAINT admin_approval_min_two_ck CHECK (required_approvals >= 2)
);
CREATE INDEX ix_admin_approval_status_expiry ON public.admin_approval_requests(status, expires_at);

CREATE TABLE public.admin_approval_votes (
  id uuid PRIMARY KEY,
  request_id uuid NOT NULL REFERENCES public.admin_approval_requests(id) ON DELETE CASCADE,
  approver_id uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  decision varchar(8) NOT NULL CHECK (decision IN ('approve','reject')),
  reason varchar(1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_admin_approval_one_vote_per_admin UNIQUE (request_id, approver_id)
);
CREATE INDEX ix_admin_approval_votes_approver ON public.admin_approval_votes(approver_id, created_at);

CREATE TABLE public.admin_telegram_updates (
  update_id bigint PRIMARY KEY,
  status varchar(16) NOT NULL DEFAULT 'processing',
  lease_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz,
  CONSTRAINT admin_telegram_updates_status_ck CHECK (status IN ('processing','processed'))
);
CREATE INDEX ix_admin_telegram_updates_lease ON public.admin_telegram_updates(status, lease_until);

CREATE TABLE public.admin_auth_attempts (
  telegram_user_id bigint PRIMARY KEY,
  failed_attempts integer NOT NULL DEFAULT 0,
  window_started_at timestamptz NOT NULL DEFAULT now(),
  locked_until timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.admin_audit_logs (
  id uuid PRIMARY KEY,
  actor_id uuid REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  action_code varchar(96) NOT NULL,
  resource_type varchar(96) NOT NULL,
  resource_id varchar(128),
  event_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_admin_audit_resource_created ON public.admin_audit_logs(resource_type, resource_id, created_at);

CREATE OR REPLACE FUNCTION public.reject_admin_audit_mutation()
RETURNS trigger LANGUAGE plpgsql AS $admin$
BEGIN
  RAISE EXCEPTION 'admin_audit_logs is append-only';
END;
$admin$;
CREATE TRIGGER admin_audit_logs_immutable
BEFORE UPDATE OR DELETE ON public.admin_audit_logs
FOR EACH ROW EXECUTE FUNCTION public.reject_admin_audit_mutation();

CREATE OR REPLACE FUNCTION public.reject_admin_approval_payload_mutation()
RETURNS trigger LANGUAGE plpgsql AS $approval$
BEGIN
  RAISE EXCEPTION 'admin_approval_requests payload is immutable';
END;
$approval$;
CREATE TRIGGER admin_approval_payload_immutable
BEFORE UPDATE OF action_code, resource_type, resource_id, payload, payload_hash, requested_by, required_approvals
ON public.admin_approval_requests
FOR EACH ROW EXECUTE FUNCTION public.reject_admin_approval_payload_mutation();

INSERT INTO public.admin_roles(id, code, name, description) VALUES
('00000000-0000-4000-8000-000000000001', 'super_admin', 'Super Admin', 'Platform owner'),
('00000000-0000-4000-8000-000000000002', 'operations_admin', 'Operations Admin', 'Daily operations'),
('00000000-0000-4000-8000-000000000003', 'finance_admin', 'Finance Admin', 'Financial operations'),
('00000000-0000-4000-8000-000000000004', 'critical_approver', 'Critical Approver', 'Independent critical approvals');

INSERT INTO public.admin_permissions(code, description) VALUES
('dashboard.read','View platform dashboard and health'),
('users.read','View customer accounts and analytics'),
('users.manage','Manage customer account status'),
('team.read','View administrative team'),
('team.invite','Invite administrators'),
('team.manage','Manage administrator access'),
('security.read','View security events and audit history'),
('security.manage','Manage security policies and sessions'),
('products.read','View catalog products'),
('products.manage','Manage products and categories'),
('suppliers.read','View supplier registry'),
('suppliers.manage','Manage supplier adapters and settings'),
('orders.read','View orders and lifecycle'),
('orders.manage','Perform permitted order operations'),
('payments.read','View payment status and records'),
('payments.configure','Configure payment adapters'),
('finance.read','View ledger and reports'),
('finance.reconcile','Run authorized reconciliation'),
('promos.read','View campaigns and promo codes'),
('promos.manage','Manage campaigns and promo codes'),
('referrals.read','View referrals, agents and VIP'),
('referrals.manage','Manage referrals and loyalty'),
('system.read','View system health and settings'),
('system.configure','Manage validated system configuration'),
('approvals.read','View approval requests'),
('approvals.decide','Approve or reject assigned requests'),
('approvals.execute','Execute approved administrative actions');

INSERT INTO public.admin_role_permissions(role_id, permission_code)
SELECT r.id, p.code
FROM public.admin_roles r CROSS JOIN public.admin_permissions p
WHERE r.code = 'super_admin'
ON CONFLICT DO NOTHING;

INSERT INTO public.admin_role_permissions(role_id, permission_code)
SELECT r.id, v.permission_code
FROM (VALUES
  ('operations_admin','dashboard.read'),('operations_admin','users.read'),('operations_admin','team.read'),
  ('operations_admin','products.read'),('operations_admin','products.manage'),
  ('operations_admin','suppliers.read'),('operations_admin','suppliers.manage'),
  ('operations_admin','orders.read'),('operations_admin','orders.manage'),
  ('operations_admin','promos.read'),('operations_admin','promos.manage'),
  ('operations_admin','referrals.read'),('operations_admin','referrals.manage'),
  ('operations_admin','system.read'),('operations_admin','approvals.read'),
  ('finance_admin','dashboard.read'),('finance_admin','users.read'),('finance_admin','team.read'),
  ('finance_admin','orders.read'),('finance_admin','payments.read'),
  ('finance_admin','finance.read'),('finance_admin','finance.reconcile'),
  ('finance_admin','promos.read'),('finance_admin','referrals.read'),
  ('finance_admin','approvals.read'),('finance_admin','approvals.decide'),
  ('critical_approver','dashboard.read'),('critical_approver','approvals.read'),
  ('critical_approver','approvals.decide'),('critical_approver','security.read')
) AS v(role_code, permission_code)
JOIN public.admin_roles r ON r.code = v.role_code
ON CONFLICT DO NOTHING;

DO $admin$
DECLARE
  table_name text;
  db_role text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'admin_roles', 'admin_permissions', 'admin_role_permissions',
    'admin_users', 'admin_user_roles', 'admin_user_permission_overrides', 'admin_user_attributes',
    'admin_sessions', 'admin_invitations', 'admin_approval_requests',
    'admin_approval_votes', 'admin_audit_logs', 'admin_auth_attempts', 'admin_telegram_updates'
  ] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
    FOREACH db_role IN ARRAY ARRAY['anon', 'authenticated', 'service_role', 'gr000kdz_app'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
      END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
      EXECUTE format(
        'CREATE POLICY admin_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)',
        table_name
      );
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    GRANT SELECT ON public.admin_roles, public.admin_permissions, public.admin_role_permissions TO gr000kdz_app;
    GRANT SELECT, INSERT, UPDATE ON public.admin_users TO gr000kdz_app;
    GRANT SELECT, INSERT, DELETE ON public.admin_user_roles, public.admin_user_permission_overrides TO gr000kdz_app;
    GRANT SELECT, INSERT, UPDATE ON public.admin_user_attributes TO gr000kdz_app;
    GRANT SELECT, INSERT, UPDATE ON public.admin_sessions, public.admin_invitations, public.admin_approval_requests TO gr000kdz_app;
    GRANT SELECT, INSERT ON public.admin_approval_votes, public.admin_audit_logs TO gr000kdz_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON public.admin_auth_attempts TO gr000kdz_app;
  END IF;
END;
$admin$;

COMMIT;
