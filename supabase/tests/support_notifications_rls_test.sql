DO $support_notifications$
DECLARE
  ticket_rls boolean;
  message_rls boolean;
  notification_rls boolean;
BEGIN
  SELECT relrowsecurity INTO ticket_rls FROM pg_class WHERE oid='public.support_tickets'::regclass;
  SELECT relrowsecurity INTO message_rls FROM pg_class WHERE oid='public.support_ticket_messages'::regclass;
  SELECT relrowsecurity INTO notification_rls FROM pg_class WHERE oid='public.notification_deliveries'::regclass;
  IF ticket_rls IS DISTINCT FROM true OR message_rls IS DISTINCT FROM true OR notification_rls IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Support and notification tables must have RLS enabled';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname='public'
      AND tablename IN ('support_tickets','support_ticket_messages','notification_deliveries')
      AND NOT ('gr000kdz_app' = ANY(roles))
  ) THEN
    RAISE EXCEPTION 'Unexpected public-facing support or notification policy';
  END IF;
  IF (SELECT count(*) FROM pg_policies
      WHERE schemaname='public'
        AND tablename IN ('support_tickets','support_ticket_messages','notification_deliveries')
        AND 'gr000kdz_app' = ANY(roles)) <> 3 THEN
    RAISE EXCEPTION 'Expected exactly three app-role policies for support and notifications';
  END IF;
  IF has_table_privilege('gr000kdz_app','public.support_ticket_messages','UPDATE')
     OR has_table_privilege('gr000kdz_app','public.support_ticket_messages','DELETE') THEN
    RAISE EXCEPTION 'Support messages must be append-only';
  END IF;
END;
$support_notifications$;
