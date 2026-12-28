-- GR000KdZ provider registry and encrypted credential vault.
BEGIN;

CREATE TABLE public.integration_providers (
  id uuid PRIMARY KEY,
  provider_code varchar(64) NOT NULL,
  display_name varchar(128) NOT NULL,
  category varchar(16) NOT NULL,
  adapter_code varchar(64) NOT NULL,
  environment varchar(16) NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'draft',
  config_version integer NOT NULL DEFAULT 1,
  config jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  updated_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_integration_provider_environment UNIQUE (provider_code, environment),
  CONSTRAINT integration_provider_category_ck CHECK (category IN ('payment','supplier')),
  CONSTRAINT integration_provider_environment_ck CHECK (environment IN ('sandbox','production')),
  CONSTRAINT integration_provider_status_ck CHECK (status IN ('draft','tested','active','disabled'))
);
CREATE INDEX ix_integration_providers_category_status ON public.integration_providers(category, status);

CREATE TABLE public.integration_secrets (
  id uuid PRIMARY KEY,
  provider_id uuid NOT NULL REFERENCES public.integration_providers(id) ON DELETE CASCADE,
  secret_name varchar(64) NOT NULL,
  ciphertext text NOT NULL,
  key_version varchar(16) NOT NULL DEFAULT 'v1',
  created_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  updated_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_integration_secret_name UNIQUE (provider_id, secret_name),
  CONSTRAINT integration_secret_name_ck CHECK (secret_name ~ '^[A-Z][A-Z0-9_]{1,63}$')
);

CREATE TABLE public.integration_test_runs (
  id uuid PRIMARY KEY,
  provider_id uuid NOT NULL REFERENCES public.integration_providers(id) ON DELETE RESTRICT,
  test_code varchar(64) NOT NULL,
  status varchar(16) NOT NULL,
  config_hash varchar(64) NOT NULL,
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  executed_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT integration_test_run_status_ck CHECK (status IN ('passed','failed'))
);
CREATE INDEX ix_integration_test_runs_provider_created ON public.integration_test_runs(provider_id, created_at);

DO $integration$
DECLARE table_name text; db_role text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['integration_providers','integration_secrets','integration_test_runs'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
    FOREACH db_role IN ARRAY ARRAY['anon','authenticated','service_role','gr000kdz_app'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
      END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
      EXECUTE format('CREATE POLICY integration_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)', table_name);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    GRANT SELECT, INSERT, UPDATE ON public.integration_providers, public.integration_secrets TO gr000kdz_app;
    GRANT SELECT, INSERT ON public.integration_test_runs TO gr000kdz_app;
  END IF;
END;
$integration$;

COMMIT;
