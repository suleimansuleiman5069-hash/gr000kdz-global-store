DO $test$
DECLARE definition text;
BEGIN
  SELECT pg_get_constraintdef(oid)
    INTO definition
  FROM pg_constraint
  WHERE conrelid = 'public.integration_providers'::regclass
    AND conname = 'integration_provider_category_ck';

  IF definition IS NULL OR position('ai' IN definition) = 0 THEN
    RAISE EXCEPTION 'AI provider category is not enabled in the integration registry';
  END IF;
END;
$test$;
