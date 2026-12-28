-- Approval-gated marketing drafts for the official Telegram channel.
BEGIN;
CREATE TABLE public.marketing_content_drafts (
  id uuid PRIMARY KEY,
  title varchar(160) NOT NULL,
  content text NOT NULL,
  content_hash varchar(64) NOT NULL,
  channel_username varchar(64) NOT NULL,
  status varchar(24) NOT NULL DEFAULT 'draft',
  provider_id uuid NOT NULL REFERENCES public.integration_providers(id) ON DELETE RESTRICT,
  model varchar(128) NOT NULL,
  created_by uuid NOT NULL REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  approval_request_id uuid REFERENCES public.admin_approval_requests(id) ON DELETE RESTRICT,
  approved_at timestamptz,
  publish_attempted_at timestamptz,
  published_at timestamptz,
  telegram_message_id bigint,
  publish_error_code varchar(64),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT marketing_content_draft_status_ck CHECK (status IN ('draft','approved','publishing','published','publish_unknown','rejected')),
  CONSTRAINT marketing_content_draft_content_length_ck CHECK (length(content) BETWEEN 1 AND 3500),
  CONSTRAINT uq_marketing_draft_approval_request UNIQUE (approval_request_id)
);
CREATE INDEX ix_marketing_content_drafts_status_created
  ON public.marketing_content_drafts(status, created_at);
ALTER TABLE public.marketing_content_drafts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.marketing_content_drafts FROM PUBLIC;
DO $marketing$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON TABLE public.marketing_content_drafts FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON TABLE public.marketing_content_drafts FROM authenticated;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    REVOKE ALL ON TABLE public.marketing_content_drafts FROM service_role;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
    REVOKE ALL ON TABLE public.marketing_content_drafts FROM gr000kdz_app;
    GRANT SELECT, INSERT, UPDATE ON public.marketing_content_drafts TO gr000kdz_app;
    CREATE POLICY marketing_app_access ON public.marketing_content_drafts
      FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true);
  END IF;
END;
$marketing$;
COMMIT;
