-- Immutable version history for provider configuration and secret rotations.
BEGIN;
CREATE TABLE public.integration_provider_config_versions (
  id uuid PRIMARY KEY,
  provider_id uuid NOT NULL REFERENCES public.integration_providers(id) ON DELETE RESTRICT,
  version integer NOT NULL,
  config jsonb NOT NULL,
  config_hash varchar(64) NOT NULL,
  change_type varchar(24) NOT NULL,
  changed_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_integration_provider_config_version UNIQUE (provider_id, version),
  CONSTRAINT integration_provider_config_version_positive_ck CHECK (version > 0),
  CONSTRAINT integration_provider_config_change_type_ck CHECK (change_type IN ('provider_created','config_updated','secret_rotated','rollback'))
);
CREATE INDEX ix_integration_provider_config_versions_provider_created
  ON public.integration_provider_config_versions(provider_id, created_at);
ALTER TABLE public.integration_provider_config_versions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.integration_provider_config_versions FROM PUBLIC;
DO $grant$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon','authenticated','service_role','gr000kdz_app'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON TABLE public.integration_provider_config_versions FROM %I', role_name);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    CREATE POLICY integration_app_access ON public.integration_provider_config_versions
      FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true);
    GRANT SELECT, INSERT ON public.integration_provider_config_versions TO gr000kdz_app;
  END IF;
END;
$grant$;
COMMIT;
