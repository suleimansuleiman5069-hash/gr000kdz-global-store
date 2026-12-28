-- Extend the encrypted provider registry to AI integrations.
BEGIN;
ALTER TABLE public.integration_providers
  DROP CONSTRAINT integration_provider_category_ck;
ALTER TABLE public.integration_providers
  ADD CONSTRAINT integration_provider_category_ck
  CHECK (category IN ('payment','supplier','ai'));
COMMIT;
